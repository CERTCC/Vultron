#!/usr/bin/env python

from collections.abc import Iterator
from typing import cast

import pytest

from test.support.act_runner import run_in_act
from test.support.case_owner import CASE_OWNER_ID
from test.support.objects import make
from test.support.use_case_ports import use_case_ports
from vultron.adapters.driven.clock import SystemClock
from vultron.adapters.driven.datalayer_sqlite import (
    SqliteDataLayer,
    reset_datalayer,
)
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.dimensions import (
    RmDimension,
)
from vultron.core.models.participant_status import ParticipantStatus
from vultron.core.models.protocols import PersistableModel
from vultron.core.states.rm import RM
from vultron.core.use_cases.triggers.case import (
    EngageCaseTriggerRequest,
    SvcEngageCaseUseCase,
)
from vultron.enums.roles import CVDRole
from vultron.errors import (
    VultronNotFoundError,
    VultronValidationError,
    VultronWiringError,
)
from vultron.wire.as2.vocab.base.objects.actors import as_Service
from vultron.wire.as2.vocab.objects.case_participant import (
    ReporterParticipant,
    as_CaseParticipant,
)
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCase,
)


def _make_actor(name: str) -> as_Service:
    return make(
        as_Service, name=name, url=f"https://example.org/{name.lower()}"
    )


def _make_actor_dl(name: str) -> tuple[as_Service, SqliteDataLayer]:
    actor = _make_actor(name)
    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=actor.id_)
    dl.clear_all()
    dl.create(actor)
    return actor, dl


def _to_ids(activity: PersistableModel) -> list[str]:
    """Extract the ``to`` field from an activity as a flat list of ID strings."""
    to = getattr(activity, "to", None)
    if isinstance(to, list):
        return [
            item if isinstance(item, str) else getattr(item, "id_", str(item))
            for item in to
        ]
    if isinstance(to, str):
        return [to]
    return []


def _make_case_with_case_manager(
    dl: SqliteDataLayer,
    actor_id: str,
    finder_id: str,
    case_actor_id: str,
) -> tuple[as_VulnerabilityCase, as_CaseParticipant]:
    case = make(
        as_VulnerabilityCase, attributed_to=CASE_OWNER_ID, name="Test Case"
    )

    actor_participant = make(
        as_CaseParticipant,
        attributed_to=actor_id,
        context=case.id_,
        case_roles=[CVDRole.VENDOR],
    )
    from vultron.wire.as2.vocab.objects.case_status import (
        as_ParticipantStatus as WireParticipantStatus,
    )

    actor_participant.participant_statuses.append(
        make(
            WireParticipantStatus,
            context=case.id_,
            rm=RmDimension(state=RM.RECEIVED),
        )
    )
    actor_participant.participant_statuses.append(
        make(
            WireParticipantStatus,
            context=case.id_,
            rm=RmDimension(state=RM.VALID),
        )
    )

    finder_participant = make(
        ReporterParticipant,
        attributed_to=finder_id,
        context=case.id_,
    )
    case_manager_participant = make(
        as_CaseParticipant,
        attributed_to=case_actor_id,
        context=case.id_,
        case_roles=[CVDRole.CASE_MANAGER],
    )

    case.actor_participant_index[actor_id] = actor_participant.id_
    case.actor_participant_index[finder_id] = finder_participant.id_
    case.actor_participant_index[case_actor_id] = case_manager_participant.id_

    case.case_participants.append(actor_participant.id_)
    case.case_participants.append(finder_participant.id_)
    case.case_participants.append(case_manager_participant.id_)

    dl.create(case)
    dl.create(actor_participant)
    dl.create(finder_participant)
    dl.create(case_manager_participant)
    return case, actor_participant


class TestEngageCaseRMTransitionViaBT:
    @pytest.fixture(autouse=True)
    def setup(self) -> Iterator[None]:
        self.vendor, self.dl = _make_actor_dl("Vendor Co")
        self.finder, _ = _make_actor_dl("Finder Co")
        self.case_actor, _ = _make_actor_dl("Case Actor")
        self.case, self.vendor_participant = _make_case_with_case_manager(
            self.dl,
            self.vendor.id_,
            self.finder.id_,
            self.case_actor.id_,
        )
        yield
        self.dl.clear_all()
        reset_datalayer(self.vendor.id_)
        reset_datalayer(self.finder.id_)
        reset_datalayer(self.case_actor.id_)

    @pytest.mark.spec("RSH-08-006")
    def test_engage_case_sends_and_leaves_rm_to_the_case_manager(self) -> None:
        """The decision is sent; the actor writes no status (RSH-08-003).

        The CASE_MANAGER records RM ACCEPTED and the replica copies the status
        it commits (CLP-07-013, CM-23-016).
        """
        request = EngageCaseTriggerRequest(
            actor_id=self.vendor.id_,
            case_id=self.case.id_,
        )
        before = set(self.dl.outbox_list())
        run_in_act(
            SvcEngageCaseUseCase(
                self.dl,
                request,
                trigger_activity=TriggerActivityAdapter(self.dl),
                clock=SystemClock(),
                **use_case_ports(self.dl),
            )
        )

        updated = self.dl.read(self.vendor_participant.id_)
        assert updated is not None
        assert isinstance(updated, CaseParticipant)
        assert updated.participant_statuses
        assert updated.participant_statuses[-1].rm.state == RM.VALID

        after = set(self.dl.outbox_list())
        new_ids = after - before
        assert new_ids, "EngageCase must queue at least one outbox activity"
        activity_id = next(iter(new_ids))
        activity = self.dl.read(activity_id)
        assert activity is not None
        to_ids = _to_ids(activity)
        assert self.case_actor.id_ in to_ids, (
            f"PCR-08-001: activity must be addressed to CaseActor; to={to_ids!r}"
        )
        assert len(to_ids) == 1, (
            f"PCR-08-001: exactly one recipient expected, got {to_ids!r}"
        )

    def test_engage_logged_with_actual_before_state(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        """Engagement reports the real RM before-state (SL-04-006, AC-15).

        The fixture seeds the vendor at RM.VALID, so the narrative line must
        read ``RM VALID → ACCEPTED`` — not a bare ``RM → ACCEPTED``.
        """
        import logging

        request = EngageCaseTriggerRequest(
            actor_id=self.vendor.id_,
            case_id=self.case.id_,
        )

        with caplog.at_level(logging.INFO):
            run_in_act(
                SvcEngageCaseUseCase(
                    self.dl,
                    request,
                    trigger_activity=TriggerActivityAdapter(self.dl),
                    clock=SystemClock(),
                    **use_case_ports(self.dl),
                )
            )

        narrative = [
            r
            for r in caplog.records
            if "engaged case" in r.getMessage() and r.levelno == logging.INFO
        ]
        assert narrative, "Expected a narrative engagement line at INFO"
        assert (
            narrative[0].getMessage()
            == f"Actor '{self.vendor.id_}' engaged case '{self.case.id_}'"
            " (RM VALID → ACCEPTED)"
        )

    def test_repeat_engage_emits_no_engagement_line(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        """Re-engaging an already-engaged case did not engage it.

        The actor's replica already holds the ACCEPTED the CASE_MANAGER
        recorded, so the engagement sent is a confirmation and the line is
        suppressed rather than claiming ``RM ACCEPTED → ACCEPTED``.
        """
        import logging

        request = EngageCaseTriggerRequest(
            actor_id=self.vendor.id_,
            case_id=self.case.id_,
        )
        participant = cast(
            CaseParticipant, self.dl.read(self.vendor_participant.id_)
        )
        participant.add_participant_status(
            make(
                ParticipantStatus,
                context=self.case.id_,
                attributed_to=self.vendor.id_,
                rm=RmDimension(state=RM.ACCEPTED),
            )
        )
        self.dl.save(participant)

        caplog.clear()
        with caplog.at_level(logging.INFO):
            run_in_act(
                SvcEngageCaseUseCase(
                    self.dl,
                    request,
                    trigger_activity=TriggerActivityAdapter(self.dl),
                    clock=SystemClock(),
                    **use_case_ports(self.dl),
                )
            )

        assert not [
            r for r in caplog.records if "engaged case" in r.getMessage()
        ], "A repeat engage is a no-op and must not claim an engagement"

    @pytest.mark.spec("RSH-08-006")
    @pytest.mark.spec("BTND-10-002")
    @pytest.mark.spec("RSH-08-012")
    def test_engage_refused_move_sends_nothing(self) -> None:
        """A closed participant's engage is refused before anything is sent.

        The trigger writes no status (RSH-08-006) but checks the move (RSH-08-012) the
        CASE_MANAGER would record: VALID → CLOSED → engage is refused.
        """
        participant = self.dl.read(self.vendor_participant.id_)
        assert isinstance(participant, CaseParticipant)
        participant.add_participant_status(
            make(
                ParticipantStatus,
                context=self.case.id_,
                attributed_to=self.vendor.id_,
                rm=RmDimension(state=RM.CLOSED),
            )
        )
        self.dl.save(participant)
        statuses_before = list(participant.participant_statuses)
        before = set(self.dl.outbox_list())

        with pytest.raises(VultronValidationError):
            run_in_act(
                SvcEngageCaseUseCase(
                    self.dl,
                    EngageCaseTriggerRequest(
                        actor_id=self.vendor.id_, case_id=self.case.id_
                    ),
                    trigger_activity=TriggerActivityAdapter(self.dl),
                    clock=SystemClock(),
                    **use_case_ports(self.dl),
                )
            )

        assert set(self.dl.outbox_list()) == before
        after = self.dl.read(self.vendor_participant.id_)
        assert isinstance(after, CaseParticipant)
        assert after.participant_statuses == statuses_before

    def test_engage_by_an_actor_with_no_participant_sends_nothing(
        self,
    ) -> None:
        """An actor the case does not index is refused and sends nothing."""
        case_solo = make(
            as_VulnerabilityCase,
            attributed_to=CASE_OWNER_ID,
            name="Unseated Case",
        )
        self.dl.create(case_solo)
        before = set(self.dl.outbox_list())

        with pytest.raises(VultronValidationError):
            run_in_act(
                SvcEngageCaseUseCase(
                    self.dl,
                    EngageCaseTriggerRequest(
                        actor_id=self.vendor.id_, case_id=case_solo.id_
                    ),
                    trigger_activity=TriggerActivityAdapter(self.dl),
                    clock=SystemClock(),
                    **use_case_ports(self.dl),
                )
            )

        assert set(self.dl.outbox_list()) == before

    def test_engage_case_rm_not_updated_when_no_participant(self) -> None:
        case_solo = make(
            as_VulnerabilityCase, attributed_to=CASE_OWNER_ID, name="Solo Case"
        )
        case_solo.actor_participant_index[self.vendor.id_] = (
            f"{case_solo.id_}/participants/vendor"
        )
        self.dl.create(case_solo)

        request = EngageCaseTriggerRequest(
            actor_id=self.vendor.id_,
            case_id=case_solo.id_,
        )
        with pytest.raises(VultronValidationError):
            run_in_act(
                SvcEngageCaseUseCase(
                    self.dl,
                    request,
                    trigger_activity=TriggerActivityAdapter(self.dl),
                    clock=SystemClock(),
                    **use_case_ports(self.dl),
                )
            )

    def test_engage_case_unknown_actor_raises_not_found(self) -> None:
        """Ported from the retired ``TriggerService`` suite (#3833)."""
        request = EngageCaseTriggerRequest(
            actor_id="urn:uuid:no-such-actor", case_id=self.case.id_
        )
        with pytest.raises(VultronNotFoundError):
            run_in_act(
                SvcEngageCaseUseCase(
                    self.dl,
                    request,
                    trigger_activity=TriggerActivityAdapter(self.dl),
                    clock=SystemClock(),
                    **use_case_ports(self.dl),
                )
            )

    def test_engage_case_unknown_case_raises_not_found(self) -> None:
        """Ported from the retired ``TriggerService`` suite (#3833)."""
        request = EngageCaseTriggerRequest(
            actor_id=self.vendor.id_, case_id="urn:uuid:no-such-case"
        )
        with pytest.raises(VultronNotFoundError):
            run_in_act(
                SvcEngageCaseUseCase(
                    self.dl,
                    request,
                    trigger_activity=TriggerActivityAdapter(self.dl),
                    clock=SystemClock(),
                    **use_case_ports(self.dl),
                )
            )


def test_a_run_that_recorded_no_rm_before_state_is_a_wiring_fault() -> None:
    """The narrative log never guesses the state engage moved from."""
    dl = SqliteDataLayer("sqlite:///:memory:", actor_id="urn:test:actor")
    use_case = SvcEngageCaseUseCase(
        dl,
        EngageCaseTriggerRequest(
            actor_id="urn:test:actor", case_id="urn:uuid:case"
        ),
        trigger_activity=None,
        clock=SystemClock(),
        **use_case_ports(dl),
    )

    use_case._result_out = {}  # as a run that never ticked the lookup leaves it

    with pytest.raises(VultronWiringError, match="no RM state"):
        use_case._rm_before()
