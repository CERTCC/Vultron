#  Copyright (c) 2025-2026 Carnegie Mellon University and Contributors.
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
"""Tests for case-related use-case engage/defer handlers."""

import logging

import pytest

from test.support.act_runner import run_in_act
from test.support.case_owner import CASE_OWNER_ID
from test.support.embargo_register import register
from test.support.future_dates import days_from_now
from test.support.objects import authored_at, make
from test.support.received import (
    TEST_SENDER_POSITION,
    in_step_position,
    with_evidence,
)
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.sync_activity_adapter import SyncActivityAdapter
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.adapters.driven.wire_render.as2 import As2WireRenderAdapter
from vultron.core.models.activity import VultronActivity
from vultron.core.models.base import CoreObject
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.dimensions import RmDimension
from vultron.core.models.embargo_event import EmbargoEvent
from vultron.core.models.events import MessageSemantics
from vultron.core.models.events.case import (
    DeferCaseReceivedEvent,
    EngageCaseReceivedEvent,
)
from vultron.core.models.participant_status import ParticipantStatus
from vultron.core.models.refusal_wording import with_refusal_group
from vultron.core.models.use_case_result import (
    HandlerDisposition,
    HandlerResult,
)
from vultron.core.states.rm import RM
from vultron.core.use_cases.received.case.engage_defer import (
    DeferCaseReceivedUseCase,
    EngageCaseReceivedUseCase,
)
from vultron.enums.roles import CVDRole
from vultron.wire.as2.vocab.base.objects.activities.transitive import (
    as_Announce,
)


def _addressed_activity(
    type_: str, sender_id: str, receiver_id: str, case_id: str
) -> VultronActivity:
    """The Join/Ignore an event carries, addressed to its receiver (HP-01-005)."""
    return make(
        VultronActivity,
        type_=type_,
        actor=sender_id,
        to=[receiver_id],
        object_=make(
            VulnerabilityCase, attributed_to=CASE_OWNER_ID, id_=case_id
        ),
        context=case_id,
    )


def _addressees(activity: as_Announce) -> list[str]:
    """The ids *activity* names in ``to``, one per entry."""
    to = activity.to
    entries = to if isinstance(to, list) else [] if to is None else [to]
    return [
        e if isinstance(e, str) else str(getattr(e, "id_", e)) for e in entries
    ]


class TestEngageDeferCaseBTFailureReason:
    """Regression tests for BUG-471.6.

    When EngageCaseBT or DeferCaseBT fails (e.g., no participant record
    exists for the given actor), the WARNING log must include a non-empty
    failure reason — not a trailing colon with nothing after it.
    """

    # The received-side tree executes under the case manager
    # (BT-17-005), so this names the store it runs in.
    _CASE_MANAGER_ID = "https://example.org/actors/coordinator-failreason"

    @pytest.fixture
    def case_id(self) -> str:
        return "urn:uuid:338a1bc3-0000-0000-0000-000000000001"

    @pytest.fixture
    def dl(self, case_id: str) -> SqliteDataLayer:
        """The receiver's store, holding the case but no sender record."""
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id=self._CASE_MANAGER_ID,
        )
        dl.create(
            make(VulnerabilityCase, attributed_to=CASE_OWNER_ID, id_=case_id)
        )
        return dl

    @pytest.fixture
    def actor_id(self) -> str:
        return "https://example.org/actors/vendor"

    def _engage_event(
        self, actor_id: str, case_id: str
    ) -> EngageCaseReceivedEvent:
        return with_evidence(
            EngageCaseReceivedEvent(
                ledger_position=TEST_SENDER_POSITION,
                activity_id="https://example.org/activities/engage-001",
                actor_id=actor_id,
                object_=make(CoreObject, id_=case_id),
                semantic_type=MessageSemantics.ENGAGE_CASE,
                activity=_addressed_activity(
                    "Join", actor_id, self._CASE_MANAGER_ID, case_id
                ),
            )
        )

    def _defer_event(
        self, actor_id: str, case_id: str
    ) -> DeferCaseReceivedEvent:
        return with_evidence(
            DeferCaseReceivedEvent(
                ledger_position=TEST_SENDER_POSITION,
                activity_id="https://example.org/activities/defer-001",
                actor_id=actor_id,
                object_=make(CoreObject, id_=case_id),
                semantic_type=MessageSemantics.DEFER_CASE,
                activity=_addressed_activity(
                    "Ignore", actor_id, self._CASE_MANAGER_ID, case_id
                ),
            )
        )

    def test_engage_case_failure_reason_is_nonempty(
        self,
        dl: SqliteDataLayer,
        actor_id: str,
        case_id: str,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """EngageCaseBT WARNING includes a non-empty failure reason.

        When SenderIsParticipantNode fails (no participant record),
        the warning must name the failing node, not end with a bare colon.
        """
        event = self._engage_event(actor_id, case_id)

        with caplog.at_level(logging.WARNING):
            result = run_in_act(
                EngageCaseReceivedUseCase(
                    dl,
                    event,
                    trigger_activity=TriggerActivityAdapter(dl),
                    wire_render_port=As2WireRenderAdapter(),
                    sync_port=SyncActivityAdapter(dl),
                )
            )

        # HP-01-003: an actor with no participant record is refused.
        assert result.disposition == HandlerDisposition.REFUSED
        assert result.reason

        records = [
            r
            for r in caplog.records
            if r.message.startswith("EngageCaseBT refused activity")
        ]
        assert len(records) == 1, "Expected one EngageCaseBT refusal line"
        # The runner's line ends with the reason the handler reports.
        assert records[0].message.endswith(
            f": {with_refusal_group(result.reason)}"
        ), (
            "EngageCaseBT refusal line must carry the reported reason; "
            f"got: {records[0].message!r}"
        )

    def test_defer_case_failure_reason_is_nonempty(
        self,
        dl: SqliteDataLayer,
        actor_id: str,
        case_id: str,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """DeferCaseBT WARNING includes a non-empty failure reason.

        When SenderIsParticipantNode fails (no participant record),
        the warning must name the failing node, not end with a bare colon.
        """
        event = self._defer_event(actor_id, case_id)

        with caplog.at_level(logging.WARNING):
            result = run_in_act(
                DeferCaseReceivedUseCase(
                    dl,
                    event,
                    trigger_activity=TriggerActivityAdapter(dl),
                    wire_render_port=As2WireRenderAdapter(),
                    sync_port=SyncActivityAdapter(dl),
                )
            )

        # HP-01-003: an actor with no participant record is refused.
        assert result.disposition == HandlerDisposition.REFUSED
        assert result.reason

        records = [
            r
            for r in caplog.records
            if r.message.startswith("DeferCaseBT refused activity")
        ]
        assert len(records) == 1, "Expected one DeferCaseBT refusal line"
        # The runner's line ends with the reason the handler reports.
        assert records[0].message.endswith(
            f": {with_refusal_group(result.reason)}"
        ), (
            "DeferCaseBT refusal line must carry the reported reason; "
            f"got: {records[0].message!r}"
        )


class TestEngageCaseStoresNoEmbeddedParticipants:
    """EngageCaseReceivedUseCase stores no record a Join's snapshot carries.

    ``Join(VulnerabilityCase)`` goes to the CASE_MANAGER, which already holds
    every record the snapshot names.  A participant's view of them is no
    ledger entry, so storing it would change the case file with nothing a
    replica can copy (CLP-07-013, CM-23-016).  A stranger's Engage stores
    nothing either (HP-01-006, #4696).
    """

    # The received-side tree executes under the case manager
    # (BT-17-005), so this names the store it runs in.
    _CASE_MANAGER_ID = "https://example.org/actors/coordinator-embedded"

    _ACTOR_ID = "https://vendor.example.org/actors/vendor"
    _CASE_ID = "https://example.org/cases/case-573-001"
    _PARTICIPANT_ID = f"{_CASE_ID}/participants/vendor"
    _OTHER_ACTOR_ID = "https://finder.example.org/actors/finder"
    _OTHER_PARTICIPANT_ID = f"{_CASE_ID}/participants/finder"

    @pytest.fixture
    def dl(self) -> SqliteDataLayer:
        return SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id=self._CASE_MANAGER_ID,
        )

    @pytest.fixture
    def dl_holding_the_sender(self, dl: SqliteDataLayer) -> SqliteDataLayer:
        """The receiver's case, listing the sender's own participant."""
        dl.create(
            make(
                CaseParticipant,
                id_=self._PARTICIPANT_ID,
                attributed_to=self._ACTOR_ID,
                context=self._CASE_ID,
            )
        )
        dl.create(
            make(
                VulnerabilityCase,
                attributed_to=CASE_OWNER_ID,
                id_=self._CASE_ID,
                case_participants=[self._PARTICIPANT_ID],
            )
        )
        return dl

    @pytest.fixture
    def case_with_inline_participant(self) -> VulnerabilityCase:
        """VulnerabilityCase carrying the sender's and another participant
        inline; the receiver holds no record of the other one."""
        participants = [
            make(
                CaseParticipant,
                id_=self._PARTICIPANT_ID,
                attributed_to=self._ACTOR_ID,
                context=self._CASE_ID,
            ),
            make(
                CaseParticipant,
                id_=self._OTHER_PARTICIPANT_ID,
                attributed_to=self._OTHER_ACTOR_ID,
                context=self._CASE_ID,
            ),
        ]
        case = make(
            VulnerabilityCase, attributed_to=CASE_OWNER_ID, id_=self._CASE_ID
        )
        object.__setattr__(case, "case_participants", participants)
        return case

    @pytest.fixture
    def engage_event_with_inline_case(
        self, case_with_inline_participant: VulnerabilityCase
    ) -> EngageCaseReceivedEvent:
        return with_evidence(
            EngageCaseReceivedEvent(
                ledger_position=TEST_SENDER_POSITION,
                activity_id="https://example.org/activities/engage-573",
                actor_id=self._ACTOR_ID,
                object_=case_with_inline_participant,
                semantic_type=MessageSemantics.ENGAGE_CASE,
                activity=_addressed_activity(
                    "Join",
                    self._ACTOR_ID,
                    self._CASE_MANAGER_ID,
                    self._CASE_ID,
                ),
            )
        )

    def _execute(
        self, dl: SqliteDataLayer, event: EngageCaseReceivedEvent
    ) -> HandlerResult:
        return run_in_act(
            EngageCaseReceivedUseCase(
                dl,
                event,
                trigger_activity=TriggerActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(dl),
            )
        )

    @pytest.mark.spec("CLP-07-013")
    def test_an_admitted_senders_snapshot_records_are_not_stored(
        self,
        dl_holding_the_sender: SqliteDataLayer,
        engage_event_with_inline_case: EngageCaseReceivedEvent,
    ) -> None:
        """Only the records the case file already holds stay; none is added."""
        self._execute(dl_holding_the_sender, engage_event_with_inline_case)

        assert dl_holding_the_sender.read(self._OTHER_PARTICIPANT_ID) is None

    @pytest.mark.spec("HP-01-006")
    def test_a_refused_senders_snapshot_stores_nothing(
        self,
        dl: SqliteDataLayer,
        engage_event_with_inline_case: EngageCaseReceivedEvent,
    ) -> None:
        """The sender guard runs before the snapshot steps: an Engage from a
        sender the receiver cannot place in the case writes nothing (#4696).
        """
        result = self._execute(dl, engage_event_with_inline_case)

        assert result.disposition == HandlerDisposition.REFUSED
        assert dl.read(self._PARTICIPANT_ID) is None
        assert dl.read(self._OTHER_PARTICIPANT_ID) is None
        assert dl.list_objects("CaseParticipant") == []

    def test_bare_string_participant_is_not_stored(
        self, dl: SqliteDataLayer
    ) -> None:
        """When case_participants contains bare strings, nothing is stored.

        store_embedded_participants is idempotent on strings; no error and
        no false record is created (#573 does not regress bare-string path).
        """
        case_str_participants = make(
            VulnerabilityCase, attributed_to=CASE_OWNER_ID, id_=self._CASE_ID
        )
        object.__setattr__(
            case_str_participants, "case_participants", [self._PARTICIPANT_ID]
        )  # bare string
        event = with_evidence(
            EngageCaseReceivedEvent(
                ledger_position=TEST_SENDER_POSITION,
                activity_id="https://example.org/activities/engage-573-str",
                actor_id=self._ACTOR_ID,
                object_=case_str_participants,
                semantic_type=MessageSemantics.ENGAGE_CASE,
                activity=_addressed_activity(
                    "Join",
                    self._ACTOR_ID,
                    self._CASE_MANAGER_ID,
                    self._CASE_ID,
                ),
            )
        )
        self._execute(dl, event)

        stored = dl.read(self._PARTICIPANT_ID)
        assert stored is None, (
            "store_embedded_participants must skip bare string participant "
            "refs — no CaseParticipant record should be created for a bare "
            "string"
        )


class TestEngageCaseLedgerCommit:
    """EngageCaseReceivedUseCase must commit an engage_case ledger entry.

    Regression for #2300: the blackboard actor_id was set to the sender's ID
    (request.actor_id) instead of the receiving CaseActor's ID
    (request.receiving_actor_id).  CheckIsCaseManagerNode compared the sender
    against the case's CASE_MANAGER, found a mismatch, and skipped the commit
    via the "not a case manager" guard path.  No ledger entry was ever written.
    """

    _SENDER_ID = "https://example.org/actors/vendor-2300"
    _CASE_MANAGER_ID = "https://example.org/actors/coordinator-2300"
    _CASE_ID = "https://example.org/cases/case-2300"
    _VENDOR_PARTICIPANT_ID = f"{_CASE_ID}/participants/vendor"
    _CM_PARTICIPANT_ID = f"{_CASE_ID}/participants/coordinator"

    @pytest.fixture
    def dl(self) -> SqliteDataLayer:
        return SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id=self._CASE_MANAGER_ID,
        )

    @pytest.fixture
    def seeded_dl(self, dl: SqliteDataLayer) -> SqliteDataLayer:
        return self._seed(dl)

    @classmethod
    def _seed(cls, dl: SqliteDataLayer) -> SqliteDataLayer:
        """*dl*'s replica of the case: vendor participant plus the CM."""
        from vultron.core.models.actor import VultronService

        dl.create(make(VultronService, id_=cls._SENDER_ID, name="Vendor"))

        vendor_p = make(
            CaseParticipant,
            id_=cls._VENDOR_PARTICIPANT_ID,
            attributed_to=cls._SENDER_ID,
            context=cls._CASE_ID,
            participant_statuses=[
                make(
                    ParticipantStatus,
                    attributed_to=cls._SENDER_ID,
                    context=cls._CASE_ID,
                    rm=RmDimension(state=RM.RECEIVED),
                ),
                make(
                    ParticipantStatus,
                    attributed_to=cls._SENDER_ID,
                    context=cls._CASE_ID,
                    rm=RmDimension(state=RM.VALID),
                ),
            ],
        )
        dl.create(vendor_p)

        dl.create(
            make(VultronService, id_=cls._CASE_MANAGER_ID, name="Coordinator")
        )

        cm_p = make(
            CaseParticipant,
            id_=cls._CM_PARTICIPANT_ID,
            attributed_to=cls._CASE_MANAGER_ID,
            context=cls._CASE_ID,
            case_roles=[CVDRole.CASE_MANAGER, CVDRole.COORDINATOR],
        )
        dl.create(cm_p)

        # attributed_to triggers genesis_hash computation (CLP-08-001/002).
        case = make(
            VulnerabilityCase,
            id_=cls._CASE_ID,
            name="Ledger Commit Regression Case #2300",
            attributed_to=cls._CASE_MANAGER_ID,
            case_participants=[
                cls._VENDOR_PARTICIPANT_ID,
                cls._CM_PARTICIPANT_ID,
            ],
            actor_participant_index={
                cls._SENDER_ID: cls._VENDOR_PARTICIPANT_ID,
                cls._CASE_MANAGER_ID: cls._CM_PARTICIPANT_ID,
            },
        )
        dl.create(case)
        return dl

    def _engage_event(self, dl: SqliteDataLayer) -> EngageCaseReceivedEvent:
        # object_ must be a VulnerabilityCase so the canonical-entry validator
        # sees type="VulnerabilityCase" and recognises the ("Join","VulnerabilityCase")
        # pair as canonical (CLP-canonical-pairs / _CANONICAL_PAIRS check).
        return with_evidence(
            EngageCaseReceivedEvent(
                ledger_position=in_step_position(dl, self._CASE_ID),
                activity_id=f"{self._CASE_ID}/activities/engage-2300",
                actor_id=self._SENDER_ID,
                receiving_actor_id=self._CASE_MANAGER_ID,
                object_=make(CoreObject, id_=self._CASE_ID),
                semantic_type=MessageSemantics.ENGAGE_CASE,
                activity=make(
                    VultronActivity,
                    type_="Join",
                    actor=self._SENDER_ID,
                    to=[self._CASE_MANAGER_ID],
                    object_=make(
                        VulnerabilityCase,
                        attributed_to=CASE_OWNER_ID,
                        id_=self._CASE_ID,
                    ),
                    context=self._CASE_ID,
                ),
            )
        )

    def test_engage_case_commits_ledger_entry_when_receiving_actor_is_case_manager(
        self, seeded_dl: SqliteDataLayer
    ) -> None:
        """EngageCaseReceivedUseCase commits an engage_case ledger entry.

        The receiving actor (CaseManager) must be the executing actor so
        GuardedCommitCaseLedgerEntryBT commits the entry instead of skipping
        it via the "not a case manager" guard.  Regression for #2300.
        """
        from vultron.core.models.case_ledger_entry import (
            CaseLedgerEntry,
        )

        run_in_act(
            EngageCaseReceivedUseCase(
                seeded_dl,
                self._engage_event(seeded_dl),
                trigger_activity=TriggerActivityAdapter(seeded_dl),
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(seeded_dl),
            )
        )

        entries = seeded_dl.list_objects("CaseLedgerEntry")
        engage_entries = [
            e
            for e in entries
            if isinstance(e, CaseLedgerEntry)
            and e.semantic_type == "engage_case"
        ]
        assert len(engage_entries) == 1, (
            "Expected exactly one 'engage_case' ledger entry when "
            "receiving_actor_id is the CaseManager — regression for #2300"
        )

    @staticmethod
    def _queued_announces(dl: SqliteDataLayer) -> list[as_Announce]:
        """Queued case-update Announces.

        Each committed entry also goes to the participants as an
        ``Add(CaseLedgerEntry)`` (SYNC-02-003, ADR-0204); that replication is
        not an ``Announce``, so it is not counted with the case broadcast.
        """
        queued = [dl.read(activity_id) for activity_id in dl.outbox_list()]
        return [a for a in queued if isinstance(a, as_Announce)]

    @pytest.mark.spec("CM-06-003")
    @pytest.mark.spec("RF-08-005")
    def test_engage_received_by_case_manager_broadcasts(
        self, seeded_dl: SqliteDataLayer
    ) -> None:
        """The CASE_MANAGER announces the updated case under its own URL.

        The ``Announce``'s ``actor`` is the CASE_MANAGER, so a recipient knows
        whom to fetch current case state from (CM-06-001, CM-06-003).
        """
        event = self._engage_event(seeded_dl)
        run_in_act(
            EngageCaseReceivedUseCase(
                seeded_dl,
                event,
                trigger_activity=TriggerActivityAdapter(seeded_dl),
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(seeded_dl),
            )
        )

        announces = self._queued_announces(seeded_dl)
        # One case copy to each participant sent content, addressed to it
        # alone (OX-08-005, ADR-0232).
        assert len(announces) >= 1
        recipients = [_addressees(a) for a in announces]
        assert all(len(to) == 1 for to in recipients), recipients
        assert len({a.id_ for a in announces}) == len(announces)
        for announce in announces:
            assert announce.actor == self._CASE_MANAGER_ID
            # The case copy names the received Join it follows (RF-08-005).
            assert announce.in_reply_to == event.activity_id

    @pytest.mark.spec("CM-10-004")
    @pytest.mark.spec("PCR-02-006")
    def test_engage_broadcast_withholds_the_case_from_an_inert_participant(
        self, seeded_dl: SqliteDataLayer, caplog: pytest.LogCaptureFixture
    ) -> None:
        """An invited-but-not-joined participant gets no case announcement.

        The exclusions node names it in one operator-visible line, and the
        broadcast leaves it out of the ``Announce`` recipients (CM-10-004).
        """
        inert_actor_id = "https://example.org/actors/invitee-2300"
        inert_participant_id = f"{self._CASE_ID}/participants/invitee"
        seeded_dl.create(
            make(
                CaseParticipant,
                id_=inert_participant_id,
                attributed_to=inert_actor_id,
                context=self._CASE_ID,
                joined=False,
            )
        )
        case = seeded_dl.read(self._CASE_ID)
        assert isinstance(case, VulnerabilityCase)
        case.case_participants.append(inert_participant_id)
        case.actor_participant_index[inert_actor_id] = inert_participant_id
        seeded_dl.save(case)

        with caplog.at_level(
            logging.INFO, logger="vultron.core.behaviors.case.update_support"
        ):
            run_in_act(
                EngageCaseReceivedUseCase(
                    seeded_dl,
                    self._engage_event(seeded_dl),
                    trigger_activity=TriggerActivityAdapter(seeded_dl),
                    wire_render_port=As2WireRenderAdapter(),
                    sync_port=SyncActivityAdapter(seeded_dl),
                )
            )

        announces = self._queued_announces(seeded_dl)
        # The broadcast is one case copy, Announce(VulnerabilityCase), to
        # each participant sent content (ADR-0232).
        for announce in announces:
            announced = announce.object_
            assert getattr(announced, "id_", announced) == self._CASE_ID
            assert len(_addressees(announce)) == 1
        recipients = {r for a in announces for r in _addressees(a)}
        assert self._SENDER_ID in recipients
        assert inert_actor_id not in recipients
        withheld = [
            r.getMessage()
            for r in caplog.records
            if "not sent content on case" in r.getMessage()
        ]
        assert len(withheld) == 1
        assert inert_actor_id in withheld[0]
        assert "CM-10-004" in withheld[0]

    @pytest.mark.spec("HP-01-005")
    def test_engage_received_by_non_case_manager_is_refused(self) -> None:
        """A participant that is not the CASE_MANAGER refuses the Join.

        ``BroadcastCaseUpdateNode`` authors the ``Announce`` as the executing
        actor, so without a role gate every replica that received the Join
        re-broadcast canonical case state under its own name.  The gate skips
        the work and the handler reports the misaddressed Join as a refusal,
        never as applied (HP-01-005).
        """
        finder_id = "https://example.org/actors/finder-2300"
        dl = self._seed(
            SqliteDataLayer("sqlite:///:memory:", actor_id=finder_id)
        )
        event = self._engage_event(dl)
        assert event.activity is not None
        # Addressed to the finder too, so the run reaches the role gate this
        # test exercises rather than stopping at the door (HP-01-005).
        event = event.model_copy(
            update={
                "receiving_actor_id": finder_id,
                "activity": event.activity.model_copy(
                    update={"to": [self._CASE_MANAGER_ID, finder_id]}
                ),
            }
        )

        result = run_in_act(
            EngageCaseReceivedUseCase(
                dl,
                event,
                trigger_activity=TriggerActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(dl),
            )
        )

        assert result.disposition is HandlerDisposition.REFUSED
        assert result.reason is not None
        assert "not the CASE_MANAGER" in result.reason
        assert dl.outbox_list() == []
        assert dl.list_objects("CaseLedgerEntry") == []

    def test_engage_without_receiving_actor_executes_as_store_owner(
        self, seeded_dl: SqliteDataLayer
    ) -> None:
        """No ``receiving_actor_id`` → the store's owner, never the sender.

        The fallback used to be ``request.actor_id``, so the CASE_MANAGER's own
        replica ran the tree as the vendor and skipped its commit (BT-17-006).
        """
        event = self._engage_event(seeded_dl).model_copy(
            update={"receiving_actor_id": None}
        )

        run_in_act(
            EngageCaseReceivedUseCase(
                seeded_dl,
                event,
                trigger_activity=TriggerActivityAdapter(seeded_dl),
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(seeded_dl),
            )
        )

        # The act, then the status it wrote as its own entry (CLP-07-013).
        assert [
            e.semantic_type
            for e in seeded_dl.list_objects("CaseLedgerEntry")
            if isinstance(e, CaseLedgerEntry)
        ] == ["engage_case", "add_participant_status_to_participant"]

    def test_engage_case_transitions_vendor_rm_to_accepted(
        self, seeded_dl: SqliteDataLayer
    ) -> None:
        """EngageCaseReceivedUseCase still transitions the engaging actor's RM to ACCEPTED.

        Verifies that fixing the receiving_actor_id does not break the RM
        transition for the sending actor (the actor who engaged the case).
        """
        result = run_in_act(
            EngageCaseReceivedUseCase(
                seeded_dl,
                self._engage_event(seeded_dl),
                trigger_activity=TriggerActivityAdapter(seeded_dl),
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(seeded_dl),
            )
        )
        assert result.disposition == HandlerDisposition.APPLIED

        updated = seeded_dl.read(self._VENDOR_PARTICIPANT_ID)
        assert isinstance(updated, CaseParticipant)
        latest_status = updated.participant_statuses[-1]
        assert latest_status.rm.state == RM.ACCEPTED

    def _carried_embargo(self) -> EmbargoEvent:
        return make(
            EmbargoEvent,
            id_=f"{self._CASE_ID}/embargo_events/carried",
            context=self._CASE_ID,
            end_time=days_from_now(45),
        )

    def _engage_carrying(
        self, dl: SqliteDataLayer, embargo: EmbargoEvent
    ) -> EngageCaseReceivedEvent:
        """The Engage, its case snapshot naming *embargo* inline."""
        snapshot = make(
            VulnerabilityCase,
            attributed_to=CASE_OWNER_ID,
            id_=self._CASE_ID,
            embargo_register=register(active=embargo),
        )
        return self._engage_event(dl).model_copy(update={"object_": snapshot})

    def _execute(
        self, dl: SqliteDataLayer, event: EngageCaseReceivedEvent
    ) -> HandlerResult:
        return run_in_act(
            EngageCaseReceivedUseCase(
                dl,
                event,
                trigger_activity=TriggerActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(dl),
            )
        )

    @pytest.mark.spec("CLP-10-006")
    @pytest.mark.spec("CLP-10-010")
    def test_a_refused_engage_stores_no_carried_embargo(self) -> None:
        """A refusal writes nothing: the carried embargo is stored only as an
        effect of the committed act, never among the guards (#5395).

        The Engage reaches a participant that is not the CASE_MANAGER, which
        refuses it and commits nothing (HP-01-005).
        """
        finder_id = "https://example.org/actors/finder-2300"
        dl = self._seed(
            SqliteDataLayer("sqlite:///:memory:", actor_id=finder_id)
        )
        embargo = self._carried_embargo()
        event = self._engage_carrying(dl, embargo)
        assert event.activity is not None
        event = event.model_copy(
            update={
                "receiving_actor_id": finder_id,
                "activity": event.activity.model_copy(
                    update={"to": [self._CASE_MANAGER_ID, finder_id]}
                ),
            }
        )

        result = self._execute(dl, event)

        assert result.disposition is HandlerDisposition.REFUSED
        assert dl.list_objects("CaseLedgerEntry") == []
        assert dl.read(embargo.id_) is None

    @pytest.mark.spec("AKM-03-005")
    def test_an_admitted_engage_stores_no_carried_embargo(
        self, seeded_dl: SqliteDataLayer
    ) -> None:
        """A Join names its case, so the admitted act stores nothing of a
        case another sender still carries in it (ADR-0165)."""
        embargo = self._carried_embargo()

        result = self._execute(
            seeded_dl, self._engage_carrying(seeded_dl, embargo)
        )

        assert result.disposition is HandlerDisposition.APPLIED
        assert seeded_dl.read(embargo.id_) is None


class TestDeferCaseLedgerCommit:
    """DeferCaseReceivedUseCase must commit a defer_case ledger entry.

    Symmetric regression for #2300 on the defer path.
    """

    _SENDER_ID = "https://example.org/actors/vendor-2300-defer"
    _CASE_MANAGER_ID = "https://example.org/actors/coordinator-2300-defer"
    _CASE_ID = "https://example.org/cases/case-2300-defer"
    _VENDOR_PARTICIPANT_ID = f"{_CASE_ID}/participants/vendor"
    _CM_PARTICIPANT_ID = f"{_CASE_ID}/participants/coordinator"

    @pytest.fixture
    def dl(self) -> SqliteDataLayer:
        return SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id=self._CASE_MANAGER_ID,
        )

    @pytest.fixture
    def seeded_dl(self, dl: SqliteDataLayer) -> SqliteDataLayer:
        return self._seed(dl)

    @classmethod
    def _seed(cls, dl: SqliteDataLayer) -> SqliteDataLayer:
        """*dl*'s replica of the case: vendor participant plus the CM."""
        from vultron.core.models.actor import VultronService

        dl.create(make(VultronService, id_=cls._SENDER_ID, name="Vendor"))
        vendor_p = make(
            CaseParticipant,
            id_=cls._VENDOR_PARTICIPANT_ID,
            attributed_to=cls._SENDER_ID,
            context=cls._CASE_ID,
            participant_statuses=[
                make(
                    ParticipantStatus,
                    attributed_to=cls._SENDER_ID,
                    context=cls._CASE_ID,
                    rm=RmDimension(state=RM.RECEIVED),
                ),
                make(
                    ParticipantStatus,
                    attributed_to=cls._SENDER_ID,
                    context=cls._CASE_ID,
                    rm=RmDimension(state=RM.VALID),
                ),
            ],
        )
        dl.create(vendor_p)
        dl.create(
            make(VultronService, id_=cls._CASE_MANAGER_ID, name="Coordinator")
        )
        cm_p = make(
            CaseParticipant,
            id_=cls._CM_PARTICIPANT_ID,
            attributed_to=cls._CASE_MANAGER_ID,
            context=cls._CASE_ID,
            case_roles=[CVDRole.CASE_MANAGER, CVDRole.COORDINATOR],
        )
        dl.create(cm_p)
        case = make(
            VulnerabilityCase,
            id_=cls._CASE_ID,
            name="Defer Ledger Commit Regression #2300",
            attributed_to=cls._CASE_MANAGER_ID,
            case_participants=[
                cls._VENDOR_PARTICIPANT_ID,
                cls._CM_PARTICIPANT_ID,
            ],
            actor_participant_index={
                cls._SENDER_ID: cls._VENDOR_PARTICIPANT_ID,
                cls._CASE_MANAGER_ID: cls._CM_PARTICIPANT_ID,
            },
        )
        dl.create(case)
        return dl

    def _defer_event(self) -> DeferCaseReceivedEvent:
        return with_evidence(
            DeferCaseReceivedEvent(
                ledger_position=TEST_SENDER_POSITION,
                activity_id=f"{self._CASE_ID}/activities/defer-2300",
                actor_id=self._SENDER_ID,
                receiving_actor_id=self._CASE_MANAGER_ID,
                object_=make(CoreObject, id_=self._CASE_ID),
                semantic_type=MessageSemantics.DEFER_CASE,
                activity=make(
                    VultronActivity,
                    type_="Ignore",
                    actor=self._SENDER_ID,
                    to=[self._CASE_MANAGER_ID],
                    object_=make(
                        VulnerabilityCase,
                        attributed_to=CASE_OWNER_ID,
                        id_=self._CASE_ID,
                    ),
                    context=self._CASE_ID,
                ),
            )
        )

    def test_defer_without_receiving_actor_executes_as_store_owner(
        self, seeded_dl: SqliteDataLayer
    ) -> None:
        """No ``receiving_actor_id`` → the store's owner, never the sender."""
        event = self._defer_event().model_copy(
            update={"receiving_actor_id": None}
        )

        run_in_act(
            DeferCaseReceivedUseCase(
                seeded_dl,
                event,
                trigger_activity=TriggerActivityAdapter(seeded_dl),
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(seeded_dl),
            )
        )

        # The act, then the status it wrote as its own entry (CLP-07-013).
        assert [
            e.semantic_type
            for e in seeded_dl.list_objects("CaseLedgerEntry")
            if isinstance(e, CaseLedgerEntry)
        ] == ["defer_case", "add_participant_status_to_participant"]

    def test_defer_case_commits_ledger_entry_when_receiving_actor_is_case_manager(
        self, seeded_dl: SqliteDataLayer
    ) -> None:
        """DeferCaseReceivedUseCase commits a defer_case ledger entry.

        Symmetric regression test to TestEngageCaseLedgerCommit for the
        defer path. Regression for #2300.
        """
        from vultron.core.models.case_ledger_entry import (
            CaseLedgerEntry,
        )

        run_in_act(
            DeferCaseReceivedUseCase(
                seeded_dl,
                self._defer_event(),
                trigger_activity=TriggerActivityAdapter(seeded_dl),
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(seeded_dl),
            )
        )

        entries = seeded_dl.list_objects("CaseLedgerEntry")
        defer_entries = [
            e
            for e in entries
            if isinstance(e, CaseLedgerEntry)
            and e.semantic_type == "defer_case"
        ]
        assert len(defer_entries) == 1, (
            "Expected exactly one 'defer_case' ledger entry when "
            "receiving_actor_id is the CaseManager — regression for #2300"
        )

    @pytest.mark.spec("HP-01-005")
    def test_defer_received_by_non_case_manager_is_refused(self) -> None:
        """A participant that is not the CASE_MANAGER refuses the Ignore.

        The RM write, the commit and the effects all sit behind the
        CASE_MANAGER gate, so the participant does nothing; it reports the
        misaddressed Ignore as a refusal, never as applied (HP-01-005).
        """
        finder_id = "https://example.org/actors/finder-2300-defer"
        dl = self._seed(
            SqliteDataLayer("sqlite:///:memory:", actor_id=finder_id)
        )
        event = self._defer_event()
        assert event.activity is not None
        # Addressed to the finder too, so the run reaches the role gate this
        # test exercises rather than stopping at the door (HP-01-005).
        event = event.model_copy(
            update={
                "receiving_actor_id": finder_id,
                "activity": event.activity.model_copy(
                    update={"to": [self._CASE_MANAGER_ID, finder_id]}
                ),
            }
        )
        participant_before = dl.read(self._VENDOR_PARTICIPANT_ID)

        result = run_in_act(
            DeferCaseReceivedUseCase(
                dl,
                event,
                trigger_activity=TriggerActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(dl),
            )
        )

        assert result.disposition is HandlerDisposition.REFUSED
        assert result.reason is not None
        assert "not the CASE_MANAGER" in result.reason
        assert dl.outbox_list() == []
        assert dl.list_objects("CaseLedgerEntry") == []
        assert dl.read(self._VENDOR_PARTICIPANT_ID) == participant_before

    def test_defer_case_transitions_vendor_rm_to_deferred(
        self, seeded_dl: SqliteDataLayer
    ) -> None:
        """DeferCaseReceivedUseCase still transitions the deferring actor's RM to DEFERRED."""
        result = run_in_act(
            DeferCaseReceivedUseCase(
                seeded_dl,
                self._defer_event(),
                trigger_activity=TriggerActivityAdapter(seeded_dl),
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(seeded_dl),
            )
        )
        assert result.disposition == HandlerDisposition.APPLIED

        updated = seeded_dl.read(self._VENDOR_PARTICIPANT_ID)
        assert isinstance(updated, CaseParticipant)
        latest_status = updated.participant_statuses[-1]
        assert latest_status.rm.state == RM.DEFERRED


class TestRegistrySuppliesTheTriggeringActivity:
    """The registry must populate ``event.activity`` for engage *and* defer.

    ``DEFER_CASE`` lacked ``include_activity=True`` while its ``ENGAGE_CASE``
    sibling had it, so a received ``Ignore(VulnerabilityCase)`` produced an event
    with no activity. The ledger snapshot was then dumped from the
    ``VultronEvent`` itself — which has neither ``type`` nor ``published`` — and
    the commit aborted at the canonical-signature check, taking the RM→DEFERRED
    transition with it when the receiving actor held CASE_MANAGER.

    The other tests in this file construct ``activity=VultronActivity(...)`` by
    hand, so they passed either way: they supplied exactly the thing the registry
    was failing to supply. These go through ``received_event`` instead, which is
    the path production uses.
    """

    _CASE_ID = "https://example.org/cases/registry-activity-1"
    _SENDER_ID = "https://example.org/actors/vendor"

    def _wire_case(self) -> VulnerabilityCase:
        from vultron.wire.as2.vocab.objects.vulnerability_case import (
            as_VulnerabilityCase,
        )

        return make(
            as_VulnerabilityCase,
            attributed_to=CASE_OWNER_ID,
            id_=self._CASE_ID,
        )

    @pytest.mark.parametrize(
        ("factory_name", "expected_semantics"),
        [
            ("rm_defer_case_activity", MessageSemantics.DEFER_CASE),
            ("rm_engage_case_activity", MessageSemantics.ENGAGE_CASE),
        ],
    )
    def test_extract_event_populates_activity(
        self, factory_name: str, expected_semantics: MessageSemantics
    ) -> None:
        from test.support.received import received_event
        from vultron.wire.as2 import factories

        activity = getattr(factories, factory_name)(
            self._wire_case(), actor=self._SENDER_ID, at=authored_at()
        )
        event = received_event(activity)

        assert event.semantic_type == expected_semantics
        assert event.activity is not None, (
            f"{factory_name}: registry did not carry the triggering activity"
        )
        # The snapshot built from it needs both of these; the event itself has
        # neither, which is why the missing activity aborted the commit.
        assert event.activity.type_
        assert event.activity.published is not None
