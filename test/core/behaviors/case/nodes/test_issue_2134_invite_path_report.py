#!/usr/bin/env python
"""Regression tests for ISSUE-2134: the invite-path replica holds the report.

An invited actor receives Announce(VulnerabilityCase) with embedded
VulnerabilityReport objects and the add_report_to_case ledger backfill.  It is
never sent the reporter's Offer, so it holds the report but no
VultronOfferRecord and answers no Offer (CM-11-020).

1. SeedAnnouncedCaseNode stores embedded VulnerabilityReport objects (AKM-02-004).
2. ApplyOfferReportFromLedgerNode stores the report and creates no
   VultronOfferRecord.
"""

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import cast

import pytest
from py_trees.common import Status

from test.core.behaviors.sync.nodes.conftest import (
    _make_event,
    _to_persistable_entry,
)
from test.support.act_clock import ACT_AT
from test.support.act_runner import run_tree
from test.support.objects import authored_at, make
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.core.behaviors.bridge import BTBridge
from vultron.core.behaviors.case.nodes.announce import SeedAnnouncedCaseNode
from vultron.core.models.actor import VultronService
from vultron.core.models.case_ledger import (
    HashChainLedgerRecord,
    compute_genesis_hash,
)
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.events import MessageSemantics
from vultron.core.models.events.actor import (
    AnnounceVulnerabilityCaseReceivedEvent,
)
from vultron.core.models.offer_record import VultronOfferRecord
from vultron.core.models.report import VulnerabilityReport
from vultron.semantic_registry import extract_event
from vultron.wire.as2.factories import announce_vulnerability_case_activity
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCase,
)
from vultron.wire.as2.vocab.objects.vulnerability_report import (
    as_VulnerabilityReport,
)

_FIXED_CREATED_AT = datetime(2024, 1, 1, 0, 0, 0, tzinfo=UTC)

CASE_OWNER_ACTOR_ID = "https://example.org/actors/case-owner"
INVITED_ACTOR_ID = "https://example.org/actors/invited-vendor"
REPORTER_ACTOR_ID = "https://example.org/actors/reporter"
CASE_ID = "https://example.org/cases/invite-path-2134"
REPORT_ID = f"urn:uuid:{uuid.uuid4()}"
OFFER_ID = f"urn:uuid:{uuid.uuid4()}"

CASE_GENESIS_HASH = compute_genesis_hash(
    CASE_ID, _FIXED_CREATED_AT, CASE_OWNER_ACTOR_ID
)


@pytest.fixture
def invited_dl() -> Iterator[SqliteDataLayer]:
    dl = SqliteDataLayer(
        "sqlite:///:memory:",
        actor_id=INVITED_ACTOR_ID,
    )
    yield dl
    dl.close()


@pytest.fixture
def invited_bridge(invited_dl: SqliteDataLayer) -> BTBridge:
    return BTBridge(datalayer=invited_dl)


def _make_wire_report() -> as_VulnerabilityReport:
    return make(
        as_VulnerabilityReport,
        id_=REPORT_ID,
        attributed_to=REPORTER_ACTOR_ID,
        content="Test vulnerability report",
    )


def _make_wire_case_with_embedded_report() -> as_VulnerabilityCase:
    """Return as_VulnerabilityCase with full embedded as_VulnerabilityReport (AKM-02-004)."""
    wire_report = _make_wire_report()
    return make(
        as_VulnerabilityCase,
        id_=CASE_ID,
        name="Invite Path Test Case",
        attributed_to=CASE_OWNER_ACTOR_ID,
        vulnerability_reports=[wire_report],
    )


def _make_announce_event(
    case_obj: as_VulnerabilityCase,
) -> AnnounceVulnerabilityCaseReceivedEvent:
    activity = announce_vulnerability_case_activity(
        case_obj, actor=CASE_OWNER_ACTOR_ID, context=CASE_ID, at=authored_at()
    )
    event = extract_event(activity)
    assert event.semantic_type == MessageSemantics.ANNOUNCE_VULNERABILITY_CASE
    return cast(AnnounceVulnerabilityCaseReceivedEvent, event)


def _make_offer_report_snapshot() -> dict:
    """Build a payload_snapshot for an add_report_to_case ledger entry.

    Mirrors what ``record_report_added_to_case`` seals when the Offer is
    known: type=Add, object={id=REPORT_ID, type=VulnerabilityReport},
    actor=case-owner, inReplyTo=OFFER_ID (#6419).
    """
    return {
        "type": "Add",
        "published": "2026-01-01T00:00:00+00:00",
        "actor": CASE_OWNER_ACTOR_ID,
        "context": CASE_ID,
        "inReplyTo": OFFER_ID,
        "object": {
            "id": REPORT_ID,
            "type": "VulnerabilityReport",
            "published": "2026-01-01T00:00:00+00:00",
            "content": "Test vulnerability report",
            "attributedTo": REPORTER_ACTOR_ID,
        },
        "target": {
            "id": CASE_ID,
            "type": "VulnerabilityCase",
        },
    }


def _make_offer_report_ledger_entry() -> CaseLedgerEntry:
    """Build a CaseLedgerEntry for an add_report_to_case canonical event."""
    snapshot = _make_offer_report_snapshot()
    return _to_persistable_entry(
        HashChainLedgerRecord(
            case_id=CASE_ID,
            log_index=1,
            object_id=REPORT_ID,
            semantic_type="add_report_to_case",
            payload_snapshot={"id": REPORT_ID, **snapshot},
            prev_log_hash=CASE_GENESIS_HASH,
            received_at=ACT_AT,
        )
    )


# ---------------------------------------------------------------------------
# Test 1: SeedAnnouncedCaseNode must store embedded VulnerabilityReport objects
# ---------------------------------------------------------------------------


class TestSeedAnnouncedCaseNodeStoresEmbeddedReports:
    """AKM-02-004: SeedAnnouncedCaseNode must store embedded VulnerabilityReport objects.

    When Announce(VulnerabilityCase) carries full VulnerabilityReport objects
    (not bare ID strings), SeedAnnouncedCaseNode must persist each embedded
    report so that invited actors have the report object available locally.

    This test FAILS before the fix (SeedAnnouncedCaseNode does not iterate
    vulnerability_reports) and PASSES after.
    """

    def test_stores_embedded_vulnerability_report(
        self, invited_bridge: BTBridge, invited_dl: SqliteDataLayer
    ) -> None:
        """Embedded VulnerabilityReport is saved to DataLayer during case seeding."""
        assert invited_dl.read(REPORT_ID) is None

        case_with_embedded_report = _make_wire_case_with_embedded_report()
        # Verify the case actually carries a full object, not a bare string.
        assert len(case_with_embedded_report.vulnerability_reports) == 1
        assert isinstance(
            case_with_embedded_report.vulnerability_reports[0],
            as_VulnerabilityReport,
        )

        announce_event = _make_announce_event(case_with_embedded_report)
        # Production path: pass the wire object directly (not to_core() —
        # to_core() collapses reports to string IDs, losing embedded objects).
        # AnnounceVulnerabilityCaseReceivedUseCase.execute() passes the wire
        # case_obj unchanged to SeedAnnouncedCaseNode.
        tree = SeedAnnouncedCaseNode(
            case_id=CASE_ID,
            case_obj=case_with_embedded_report,
            request=announce_event,
        )
        result = run_tree(
            invited_bridge,
            tree=tree,
            actor_id=INVITED_ACTOR_ID,
            activity=announce_event,
        )

        assert result.status == Status.SUCCESS
        # The report must be saved in the invited actor's DataLayer.
        stored_report = invited_dl.read(REPORT_ID)
        assert stored_report is not None, (
            "SeedAnnouncedCaseNode must store embedded VulnerabilityReport "
            "objects from Announce(VulnerabilityCase) (AKM-02-004, ISSUE-2134)"
        )

    def test_idempotent_when_report_already_present(
        self, invited_bridge: BTBridge, invited_dl: SqliteDataLayer
    ) -> None:
        """SUCCESS without error when embedded report is already in DataLayer."""
        existing_report = make(
            VulnerabilityReport,
            id_=REPORT_ID,
            attributed_to=REPORTER_ACTOR_ID,
        )
        invited_dl.save(existing_report)

        case_with_embedded_report = _make_wire_case_with_embedded_report()
        announce_event = _make_announce_event(case_with_embedded_report)

        tree = SeedAnnouncedCaseNode(
            case_id=CASE_ID,
            case_obj=case_with_embedded_report,
            request=announce_event,
        )
        result = run_tree(
            invited_bridge,
            tree=tree,
            actor_id=INVITED_ACTOR_ID,
            activity=announce_event,
        )

        assert result.status == Status.SUCCESS
        # Report still readable — no double-write clobber.
        assert invited_dl.read(REPORT_ID) is not None


# ---------------------------------------------------------------------------
# Test 2: ApplyOfferReportFromLedgerNode must create VultronOfferRecord
# ---------------------------------------------------------------------------


class TestApplyOfferReportFromLedgerNode:
    """ApplyOfferReportFromLedgerNode restores the report, not the Offer.

    When an invited actor receives the canonical ``add_report_to_case`` ledger
    entry (backfilled as part of invite/sync flow), the report is stored and
    attached to the case replica.  No VultronOfferRecord is created: the
    invitee was never sent the Offer (CM-11-020, ADR-0121).
    """

    @pytest.fixture
    def datalayer(self) -> Iterator[SqliteDataLayer]:
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id=INVITED_ACTOR_ID,
        )
        yield dl
        dl.close()

    @pytest.fixture
    def bridge(self, datalayer: SqliteDataLayer) -> BTBridge:
        return BTBridge(datalayer=datalayer)

    @pytest.fixture
    def case_actor(self, datalayer: SqliteDataLayer) -> VultronService:
        actor = make(
            VultronService,
            name="Case Actor",
            attributed_to=CASE_OWNER_ACTOR_ID,
            context=CASE_ID,
        )
        datalayer.create(actor)
        return actor

    def test_creates_no_offer_record_from_ledger_entry(
        self,
        bridge: BTBridge,
        datalayer: SqliteDataLayer,
        case_actor: VultronService,
    ) -> None:
        """No VultronOfferRecord is created: the invitee was not sent the Offer."""
        from vultron.core.behaviors.sync.nodes.offer_report_effect import (
            ApplyOfferReportFromLedgerNode,
        )

        entry = _make_offer_report_ledger_entry()
        event = _make_event(entry, actor_id=case_actor.id_)

        result = run_tree(
            bridge,
            tree=ApplyOfferReportFromLedgerNode(
                name="ApplyOfferReportFromLedger"
            ),
            actor_id=INVITED_ACTOR_ID,
            activity=event,
        )

        assert result.status == Status.SUCCESS
        assert datalayer.read(VultronOfferRecord.build_id(OFFER_ID)) is None, (
            "an invited actor was never sent the Offer(VulnerabilityReport) "
            "and must hold no record of it (CM-11-020)"
        )

    def test_stores_report_object_from_ledger_snapshot_when_absent(
        self,
        bridge: BTBridge,
        datalayer: SqliteDataLayer,
        case_actor: VultronService,
    ) -> None:
        """The full report object is reconstructed from the ledger snapshot.

        Regression for #2180: when the report is added to the case *after* the
        case was announced to an invited participant, the Announce(VulnerabilityCase)
        carried no embedded report (AKM-02-004 path is empty), so the report
        object only ever reaches the participant inside the add_report_to_case
        ledger snapshot.  ApplyOfferReportFromLedgerNode must therefore store the
        report object too, or the participant holds no copy of the report
        the case names.
        """
        from vultron.core.behaviors.sync.nodes.offer_report_effect import (
            ApplyOfferReportFromLedgerNode,
        )

        # The report object was never seeded (no embedded report in a prior
        # case announce) — the ledger snapshot is the only source.
        assert datalayer.read(REPORT_ID) is None

        entry = _make_offer_report_ledger_entry()
        event = _make_event(entry, actor_id=case_actor.id_)

        result = run_tree(
            bridge,
            tree=ApplyOfferReportFromLedgerNode(
                name="ApplyOfferReportFromLedger"
            ),
            actor_id=INVITED_ACTOR_ID,
            activity=event,
        )

        assert result.status == Status.SUCCESS
        stored_report = datalayer.read(REPORT_ID)
        assert stored_report is not None, (
            "ApplyOfferReportFromLedgerNode must store the VulnerabilityReport "
            "reconstructed from the add_report_to_case ledger snapshot when the "
            "report was not previously seeded (#2180)"
        )
        assert isinstance(stored_report, VulnerabilityReport)
        assert stored_report.id_ == REPORT_ID

    def test_skips_non_offer_report_entries(
        self,
        bridge: BTBridge,
        datalayer: SqliteDataLayer,
        case_actor: VultronService,
    ) -> None:
        """Node returns SUCCESS without creating any record for non-offer entries."""
        from vultron.core.behaviors.sync.nodes.offer_report_effect import (
            ApplyOfferReportFromLedgerNode,
        )

        # Use an invite_actor_to_case entry, not an offer entry.
        non_offer_entry = _to_persistable_entry(
            HashChainLedgerRecord(
                case_id=CASE_ID,
                log_index=2,
                object_id="https://example.org/activities/invite-01",
                semantic_type="invite_actor_to_case",
                payload_snapshot={
                    "type": "Invite",
                    "published": "2026-01-01T00:00:00+00:00",
                    "id": "https://example.org/activities/invite-01",
                    "actor": CASE_OWNER_ACTOR_ID,
                    "context": CASE_ID,
                    "object": {
                        "id": INVITED_ACTOR_ID,
                        "type": "Organization",
                    },
                    "target": {
                        "id": CASE_ID,
                        "type": "VulnerabilityCase",
                    },
                },
                prev_log_hash=CASE_GENESIS_HASH,
                received_at=ACT_AT,
            )
        )
        event = _make_event(non_offer_entry, actor_id=case_actor.id_)

        # No offer record should be created for invite events.
        offer_record_id = VultronOfferRecord.build_id(
            "https://example.org/activities/invite-01"
        )
        assert datalayer.read(offer_record_id) is None

        result = run_tree(
            bridge,
            tree=ApplyOfferReportFromLedgerNode(
                name="ApplyOfferReportFromLedger"
            ),
            actor_id=INVITED_ACTOR_ID,
            activity=event,
        )

        assert result.status == Status.SUCCESS
        assert datalayer.read(offer_record_id) is None


# ---------------------------------------------------------------------------
# Test 3: Integration — report available, no offer record
# ---------------------------------------------------------------------------


class TestInvitePathReportAvailableWithoutSpoof:
    """Integration: an invited actor holds the report but no Offer record.

    After receiving:
      - Announce(VulnerabilityCase) with embedded VulnerabilityReport
      - add_report_to_case ledger backfill entry

    The invited actor's DataLayer must contain the VulnerabilityReport object
    and no VultronOfferRecord (CM-11-020).
    """

    @pytest.fixture
    def datalayer(self) -> Iterator[SqliteDataLayer]:
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id=INVITED_ACTOR_ID,
        )
        yield dl
        dl.close()

    @pytest.fixture
    def bridge(self, datalayer: SqliteDataLayer) -> BTBridge:
        return BTBridge(datalayer=datalayer)

    @pytest.fixture
    def case_actor(self, datalayer: SqliteDataLayer) -> VultronService:
        actor = make(
            VultronService,
            name="Case Actor",
            attributed_to=CASE_OWNER_ACTOR_ID,
            context=CASE_ID,
        )
        datalayer.create(actor)
        return actor

    def test_report_available_and_no_offer_record_after_announce_and_backfill(
        self,
        bridge: BTBridge,
        datalayer: SqliteDataLayer,
        case_actor: VultronService,
    ) -> None:
        """Both VulnerabilityReport and VultronOfferRecord available without spoofing."""
        from vultron.core.behaviors.sync.nodes.offer_report_effect import (
            ApplyOfferReportFromLedgerNode,
        )

        # Step 1: invited actor receives Announce(VulnerabilityCase) with
        # embedded VulnerabilityReport.
        case_with_report = _make_wire_case_with_embedded_report()
        announce_event = _make_announce_event(case_with_report)

        seed_tree = SeedAnnouncedCaseNode(
            case_id=CASE_ID,
            case_obj=case_with_report,
            request=announce_event,
        )
        seed_result = run_tree(
            bridge,
            tree=seed_tree,
            actor_id=INVITED_ACTOR_ID,
            activity=announce_event,
        )
        assert seed_result.status == Status.SUCCESS

        # Step 2: invited actor receives the Offer(VulnerabilityReport)
        # canonical ledger backfill entry.
        offer_entry = _make_offer_report_ledger_entry()
        offer_event = _make_event(offer_entry, actor_id=case_actor.id_)

        apply_result = run_tree(
            bridge,
            tree=ApplyOfferReportFromLedgerNode(
                name="ApplyOfferReportFromLedger"
            ),
            actor_id=INVITED_ACTOR_ID,
            activity=offer_event,
        )
        assert apply_result.status == Status.SUCCESS

        # Both prerequisites for validate-report must now be satisfied.
        stored_report = datalayer.read(REPORT_ID)
        assert stored_report is not None, (
            "VulnerabilityReport must be in invited actor's DataLayer "
            "after Announce(VulnerabilityCase) with embedded report (ISSUE-2134)"
        )

        assert datalayer.read(VultronOfferRecord.build_id(OFFER_ID)) is None
        case = datalayer.read(CASE_ID)
        assert isinstance(case, as_VulnerabilityCase)
        assert REPORT_ID in [
            getattr(r, "id_", r) for r in case.vulnerability_reports
        ]
