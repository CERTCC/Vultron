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

"""Unit tests for CreateCaseProposalReceivedBT (CP-05, CP-09, ADR-0041).

Case creation at the CASE_MANAGER is one act (CLP-07-015, ADR-0146): the
case, its participants and embargo, the ``Accept`` and the
``Create(VulnerabilityCase)``, the creation entries and a contested
creation's relayed revision commit together, or nothing does and a
redelivery processes the proposal fresh.

The ``Create`` emit tests verify that
  - ``EmitCreateVulnerabilityCaseNode`` queues ``Create(VulnerabilityCase)``
    under an id derived from the proposal, carrying the inline case, the
    case URI as ``context`` and the ``Accept`` URI as ``inReplyTo``.
  - A ``Create`` that cannot be queued rolls back the ``Accept`` and the
    case with it (ADR-0146).
  - Once the creation act commits, the durable outbox retries a ``Create``
    whose first delivery attempt fails (OX-13), with no marker involved.
"""

import asyncio
import logging
from collections.abc import Callable, Iterator, Mapping
from datetime import UTC, datetime, timedelta
from typing import Any, Never, cast
from unittest.mock import patch

import py_trees
import pytest

from test.support.act_clock import ACT_AT
from test.support.act_runner import run_in_act, run_tree
from test.support.case_owner import CASE_OWNER_ID
from test.support.embargo_register import register, terminate
from test.support.ledger import fail_commits
from test.support.objects import authored_at, make, with_times
from test.support.received import MakePayload, received_event
from test.support.signing import resigned
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.sync_activity_adapter import SyncActivityAdapter
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.adapters.driven.wire_render.as2 import As2WireRenderAdapter
from vultron.adapters.driving.fastapi import outbox_handler as oh
from vultron.adapters.outbox_sealed_body import read_sealed_body_dict
from vultron.config.actor import ActorConfig
from vultron.core.behaviors.act_key_scope import with_act_keys
from vultron.core.behaviors.act_keys import (
    CASE_ID as CASE_KEY,
    SENDER_ID as SENDER_KEY,
)
from vultron.core.behaviors.bridge import BTBridge, BTExecutionResult
from vultron.core.behaviors.case.nodes import (
    EmitCreateVulnerabilityCaseNode,
    embargo_revision_relay,
)
from vultron.core.behaviors.case.nodes.proposal_announcement import (
    create_case_activity_id,
)
from vultron.core.models._helpers import _as_id
from vultron.core.models._helpers.inbound import without_proofs
from vultron.core.models.activity import VultronActivity
from vultron.core.models.actor import CoreActor
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.case_reference import CaseReferenceVisibility
from vultron.core.models.embargo_event import EmbargoEvent
from vultron.core.models.embargo_register import RegisterChange
from vultron.core.models.embargo_termination import EmbargoTermination
from vultron.core.models.events.case_proposal import (
    CreateCaseProposalReceivedEvent,
)
from vultron.core.models.participant_status import ParticipantStatus
from vultron.core.models.use_case_result import (
    HandlerDisposition,
    HandlerResult,
)
from vultron.core.models.vulnerability_item import VulnerabilityItemId
from vultron.core.states.em import EM
from vultron.core.states.rm import RM
from vultron.errors import (
    VultronActivityConstructionError,
    VultronBTInternalError,
)

# imported for vocabulary registration side-effect
from vultron.wire.as2 import signing
from vultron.wire.as2.vocab.base.objects.activities.transitive import (
    as_TransitiveActivity,
)
from vultron.wire.as2.vocab.objects.case_proposal import as_CaseProposal
from vultron.wire.as2.vocab.objects.vulnerability_case import (  # noqa: F401
    as_VulnerabilityCase,
)


@pytest.fixture
def make_payload() -> MakePayload:
    """Return a helper that extracts the received event for an AS2 activity."""
    return received_event


_CASE_ACTOR_URI = "https://example.org/case-actors/svc-1"
_VENDOR_URI = "https://example.org/vendors/acme"


def _vendor_profile(policy_duration: timedelta | None = None) -> CoreActor:
    """The proposing vendor's inline profile (CP-01-010), optionally with a
    published embargo policy of *policy_duration*."""
    from vultron.core.models.actor import VultronOrganization
    from vultron.core.models.embargo_policy import EmbargoPolicy

    if policy_duration is None:
        return make(VultronOrganization, id_=_VENDOR_URI)
    return make(
        VultronOrganization,
        id_=_VENDOR_URI,
        embargo_policy=make(
            EmbargoPolicy,
            attributed_to=_VENDOR_URI,
            preferred_duration=policy_duration,
        ),
    )


_PROPOSAL_URI = "https://example.org/proposals/p-001"


def _make_proposal() -> as_CaseProposal:
    return make(
        as_CaseProposal,
        id_=_PROPOSAL_URI,
        attributed_to=_VENDOR_URI,
        object_="https://example.org/reports/r-001",
        target=_CASE_ACTOR_URI,
    )


_RETIRED_CONSENT_KEYS = frozenset(
    {"consent", "emConsentState", "embargoAdherence"}
)

_CREATE_PARTICIPANT = "add_case_participant_to_case"
_ADD_STATUS = "add_participant_status_to_participant"


def _participant_creation_entry(
    dl: SqliteDataLayer, case_id: str, actor_uri: str
) -> CaseLedgerEntry:
    """The one ``add_case_participant_to_case`` entry for *actor_uri*'s record.

    Each seated record is committed once as it came into existence: its
    roles, its consent rows and its first status (CLP-07-013).
    """
    from test.support.ledger import ledger_entries

    matches = [
        e
        for e in ledger_entries(dl, case_id)
        if e.semantic_type == _CREATE_PARTICIPANT
        and e.payload_snapshot["object"].get("attributedTo") == actor_uri
    ]
    assert len(matches) == 1, (
        f"expected one {_CREATE_PARTICIPANT} entry for {actor_uri},"
        f" got {len(matches)} (CLP-07-013)"
    )
    return matches[0]


def _assert_entry_carries_rows_not_status_consent(
    entry: CaseLedgerEntry, participant: CaseParticipant
) -> None:
    """The record's consent rows ride on the record, never on a status.

    Consent lives on the participant's per-embargo rows (ADR-0122), so the
    created record carries the stored record's rows (CM-18-007) while no
    ``ParticipantStatus`` it carries has a retired consent key.
    """
    carried = CaseParticipant.model_validate(
        with_times(
            CaseParticipant, without_proofs(entry.payload_snapshot["object"])
        )
    )
    assert carried.id_ == participant.id_
    assert carried.embargo_consents == participant.embargo_consents, (
        "the created record must carry the stored record's consent rows"
        " (CM-18-007)"
    )
    statuses = entry.payload_snapshot["object"]["participantStatuses"]
    assert len(statuses) == 1, "only the record's first status (CLP-07-013)"
    for status in statuses:
        assert not _RETIRED_CONSENT_KEYS & set(status), (
            f"status snapshot must carry no consent keys (ADR-0122), got"
            f" {sorted(_RETIRED_CONSENT_KEYS & set(status))}"
        )


_CASE_URI = "https://example.org/cases/c-001"
_CREATE_ID = create_case_activity_id(_PROPOSAL_URI)


def _store_announced_create(
    dl: SqliteDataLayer, case_id: str = _CASE_URI
) -> None:
    """Store the Create a first delivery of ``_PROPOSAL_URI`` announced."""
    from vultron.core.models.activity import VultronCreateCaseActivity

    port = As2WireRenderAdapter()
    case = make(VulnerabilityCase, id_=case_id, attributed_to=_VENDOR_URI)
    create = make(
        VultronCreateCaseActivity,
        id_=_CREATE_ID,
        actor=_CASE_ACTOR_URI,
        object_=port.render(case),
        context=case.id_,
    )
    TriggerActivityAdapter(dl).emit_prepared_create_case(port.render(create))


def _queued_create(dl: SqliteDataLayer) -> dict[str, Any]:
    """The sealed body of the proposal's queued ``Create(VulnerabilityCase)``."""
    assert _CREATE_ID in dl.outbox_list(), "the Create must be queued"
    body = read_sealed_body_dict(dl, _CREATE_ID)
    assert body is not None, "the queued Create must have a sealed body"
    return body


@pytest.mark.spec("CP-05-005")
class _RecordGenesisCreateId(py_trees.behaviour.Behaviour):
    """Record ``/create_case_activity_id`` while the tree still ticks.

    The bridge restores the key when the execution ends, so the value the
    emit node published is observable only mid-tree.
    """

    def __init__(self, observed: dict[str, object]) -> None:
        super().__init__(name="RecordGenesisCreateId")
        self._observed = observed

    def update(self) -> py_trees.common.Status:
        self._observed["id"] = py_trees.blackboard.Blackboard.storage.get(
            "/create_case_activity_id"
        )
        return py_trees.common.Status.SUCCESS


class TestEmitCreateVulnerabilityCaseNode:
    """Unit tests for EmitCreateVulnerabilityCaseNode."""

    def _seed_case(self, dl: SqliteDataLayer, case_id: str) -> None:
        """Seed a minimal VulnerabilityCase so the case object can be built."""
        dl.save(
            make(VulnerabilityCase, id_=case_id, attributed_to=_VENDOR_URI)
        )

    def _run_node(
        self,
        dl: SqliteDataLayer,
        case_id: str | None = _CASE_URI,
        accept_id: str | None = "https://example.org/activities/a-001",
        seed: bool = True,
        with_factory: bool = True,
        observed: dict[str, object] | None = None,
    ) -> py_trees.common.Status:
        """Execute EmitCreateVulnerabilityCaseNode via BTBridge.

        With *observed*, also record the ``create_case_activity_id`` the node
        published.
        """
        if seed and case_id is not None:
            self._seed_case(dl, case_id)
        node = EmitCreateVulnerabilityCaseNode(
            proposal_id=_PROPOSAL_URI, owner_uri=_VENDOR_URI
        )
        children: list[py_trees.behaviour.Behaviour] = [node]
        if observed is not None:
            children.append(_RecordGenesisCreateId(observed))
        tree = py_trees.composites.Sequence(
            name="TestSeq", memory=False, children=children
        )
        # Pre-populate the blackboard keys the node reads.
        client = py_trees.blackboard.Client(name="TestSetup")
        if case_id is not None:
            client.register_key(
                key="case_id", access=py_trees.common.Access.WRITE
            )
            client.case_id = case_id
        if accept_id is not None:
            client.register_key(
                key="accept_activity_id", access=py_trees.common.Access.WRITE
            )
            client.accept_activity_id = accept_id

        result = run_tree(
            BTBridge(
                datalayer=dl,
                wire_render_port=As2WireRenderAdapter(),
                trigger_activity=(
                    TriggerActivityAdapter(dl) if with_factory else None
                ),
                sync_port=SyncActivityAdapter(dl),
            ),
            tree=tree,
            actor_id=_CASE_ACTOR_URI,
        )
        return result.status

    def _dl(self) -> SqliteDataLayer:
        return SqliteDataLayer("sqlite:///:memory:", actor_id=_CASE_ACTOR_URI)

    def test_queues_the_create_from_the_case_manager(self) -> None:
        """The Create is queued, sent by the CASE_MANAGER."""
        dl = self._dl()
        assert self._run_node(dl) == py_trees.common.Status.SUCCESS
        body = _queued_create(dl)
        assert body["type"] == "Create"
        assert body["actor"] == _CASE_ACTOR_URI

    def test_the_create_is_named_for_the_proposal(self) -> None:
        """The Create's id derives from the proposal, so a redelivery names
        the activity the first delivery announced (#4146)."""
        dl = self._dl()
        self._run_node(dl)
        assert _queued_create(dl)["id"] == _CREATE_ID

    def test_an_already_stored_create_is_not_queued_again(self) -> None:
        """A stored Create for this proposal means the case was announced:
        the node succeeds and queues nothing (#4146)."""
        dl = self._dl()
        _store_announced_create(dl)
        assert self._run_node(dl) == py_trees.common.Status.SUCCESS
        assert dl.outbox_list() == []

    @pytest.mark.spec("CLP-07-011")
    @pytest.mark.parametrize(
        "already_stored", [False, True], ids=["built-now", "already-stored"]
    )
    def test_publishes_the_create_the_genesis_entry_records(
        self, already_stored: bool
    ) -> None:
        """The node names its Create for the genesis commit, whether it built
        it now or found it already stored under the derived id."""
        dl = self._dl()
        if already_stored:
            _store_announced_create(dl)
        observed: dict[str, object] = {}
        assert (
            self._run_node(dl, observed=observed)
            == py_trees.common.Status.SUCCESS
        )
        assert observed["id"] == _CREATE_ID

    def test_a_create_announcing_another_case_fails_loudly(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        """A sender that reuses a proposal id for a new case finds the old
        case's Create under the derived id.  Reporting SUCCESS would leave the
        new case never announced, so the node fails and says why."""
        dl = self._dl()
        _store_announced_create(dl, case_id="https://example.org/cases/c-old")
        with caplog.at_level(logging.ERROR):
            status = self._run_node(dl)
        assert status == py_trees.common.Status.FAILURE
        assert dl.outbox_list() == []
        assert any(
            "https://example.org/cases/c-old" in r.getMessage()
            and r.levelno == logging.ERROR
            for r in caplog.records
        )

    def test_a_non_create_under_the_derived_id_fails(self) -> None:
        """Something other than a Create under the derived id announces no
        case; the node fails rather than taking it as announced."""
        dl = self._dl()
        dl.save(
            make(VulnerabilityCase, id_=_CREATE_ID, attributed_to=_VENDOR_URI)
        )
        assert self._run_node(dl) == py_trees.common.Status.FAILURE
        assert dl.outbox_list() == []

    @pytest.mark.spec("CBT-01-002")
    def test_the_creation_copy_is_delivered_in_the_create(self) -> None:
        """The bootstrap ``Create`` carries the creation copy inline.

        The case's first copy travels in the ``Create(VulnerabilityCase)``
        itself (CBT-01-002, ADR-0157), and its receiver seeds its replica
        from it (PCR-02-005); every later full copy is an
        ``Announce(VulnerabilityCase)`` (PCR-02-001).
        """
        dl = self._dl()
        assert self._run_node(dl) == py_trees.common.Status.SUCCESS
        carried = _queued_create(dl)["object"]
        assert isinstance(carried, dict), carried
        assert carried["id"] == _CASE_URI

    def _run_with_report(self) -> dict[str, Any]:
        """Run the node on a case naming a report this store holds, and return
        the queued Create's sealed body."""
        from vultron.core.models.report import VulnerabilityReport

        dl = self._dl()
        report = make(
            VulnerabilityReport,
            id_="https://example.org/reports/r-001",
            name="FDR-1",
            content="x",
            attributed_to=_VENDOR_URI,
        )
        dl.save(report)
        dl.save(
            make(
                VulnerabilityCase,
                id_=_CASE_URI,
                attributed_to=_VENDOR_URI,
                vulnerability_reports=[report.id_],
            )
        )
        assert self._run_node(dl, seed=False) == py_trees.common.Status.SUCCESS
        body = _queued_create(dl)
        assert isinstance(body["object"], dict), body["object"]
        return body

    @pytest.mark.spec("CSAF-03-008", "CSAF-03-009", "CLP-07-013", "VM-10-005")
    def test_the_items_and_references_travel_inline(self) -> None:
        """The Create carries each item and reference the case lists by id
        in full, so the owner's replica can read them (CLP-07-013)."""
        from vultron.core.models.case_reference import CaseReference
        from vultron.core.models.vulnerability_item import VulnerabilityItem

        dl = self._dl()
        item = make(
            VulnerabilityItem, ids=[VulnerabilityItemId.cve("CVE-2026-0001")]
        )
        ref = make(
            CaseReference,
            url={"href": "https://example.org/a"},
            visibility=CaseReferenceVisibility.PUBLIC_NOT_DISCLOSING,
        )
        dl.save(item)
        dl.save(ref)
        dl.save(
            make(
                VulnerabilityCase,
                id_=_CASE_URI,
                attributed_to=_VENDOR_URI,
                vulnerability_items=[item.id_],
                case_references=[ref.id_],
            )
        )
        assert self._run_node(dl, seed=False) == py_trees.common.Status.SUCCESS
        carried = _queued_create(dl)["object"]
        [carried_item] = carried["vulnerabilityItems"]
        [carried_ref] = carried["caseReferences"]
        assert (carried_item["id"], carried_item["ids"][0]["identifier"]) == (
            item.id_,
            "CVE-2026-0001",
        )
        assert carried_ref["url"]["href"] == "https://example.org/a"
        # Rendered inside the Create, under its one @context (VM-10-005).
        assert "@context" not in carried_item
        assert "@context" not in carried_ref

    @pytest.mark.parametrize(
        "field", ["vulnerability_items", "case_references"]
    )
    def test_an_unreadable_item_or_reference_queues_no_create(
        self, field: str
    ) -> None:
        """The CASE_MANAGER stored every item and reference with the case, so
        one it cannot read is a fault, not an id to send (CLP-07-013)."""
        dl = self._dl()
        dl.save(
            make(
                VulnerabilityCase,
                id_=_CASE_URI,
                attributed_to=_VENDOR_URI,
                **{field: ["https://example.org/objects/missing"]},
            )
        )
        assert self._run_node(dl, seed=False) == py_trees.common.Status.FAILURE
        assert dl.outbox_list() == []

    @pytest.mark.spec("VM-10-004")
    @pytest.mark.spec("VM-10-005")
    def test_the_carried_case_and_reports_restate_no_context(self) -> None:
        """The case and its inlined reports are rendered inside the Create,
        so the Create's own ``@context`` applies to them (#6046)."""
        body = self._run_with_report()
        assert "@context" in body, "the Create itself carries the context"
        carried = body["object"]
        (report,) = carried["vulnerabilityReports"]
        # A signed object adds only the data-integrity context its own proof
        # needs (SIG-01-005), never the Create's (VM-10-004).
        own_proof_only = [signing.DATA_INTEGRITY_CONTEXT]
        assert carried.get("@context", own_proof_only) == own_proof_only
        assert isinstance(report, dict), report
        assert report.get("@context", own_proof_only) == own_proof_only

    @pytest.mark.spec("AKM-02-004")
    @pytest.mark.spec("VM-10-001")
    def test_the_reports_travel_inline_under_their_wire_name(self) -> None:
        """The inlined reports sit under ``vulnerabilityReports``, the only
        spelling of the field on the wire; no snake_case key rides beside it
        (#6046)."""
        carried = self._run_with_report()["object"]
        assert "vulnerability_reports" not in carried
        (report,) = carried["vulnerabilityReports"]
        assert report["id"] == "https://example.org/reports/r-001"
        assert report["type"] == "VulnerabilityReport"
        assert report["name"] == "FDR-1"

    @pytest.mark.spec("EMB-18-003")
    def test_the_create_carries_the_active_embargo_inline(self) -> None:
        """The Create a recipient seeds from carries the embargo record."""
        from test.support.future_dates import days_from_now
        from vultron.core.models.embargo_event import EmbargoEvent

        dl = self._dl()
        case_id = "https://example.org/cases/c-embargo"
        embargo = make(
            EmbargoEvent,
            id_=f"{case_id}/embargo_events/e1",
            context=case_id,
            end_time=days_from_now(45),
        )
        dl.save(embargo)
        dl.save(
            make(
                VulnerabilityCase,
                id_=case_id,
                attributed_to=_CASE_ACTOR_URI,
                embargo_register=register(active=embargo),
            )
        )

        status = self._run_node(dl, case_id=case_id, seed=False)

        assert status == py_trees.common.Status.SUCCESS
        (carried,) = _queued_create(dl)["object"]["embargoRegister"]
        assert isinstance(carried, dict), carried
        assert carried["id"] == embargo.id_
        assert carried["status"] == "ACTIVE"

    @pytest.mark.spec("CP-09-004")
    def test_unreadable_participant_fails_and_queues_nothing(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        """The Create carries every participant inline, so a case naming one
        this store lacks is never sent with a bare id."""
        dl = self._dl()
        case_id = "https://example.org/cases/c-unheld-participant"
        dl.save(
            make(
                VulnerabilityCase,
                id_=case_id,
                attributed_to=_CASE_ACTOR_URI,
                case_participants=[f"{case_id}/participants/unheld"],
            )
        )

        with caplog.at_level(logging.ERROR):
            status = self._run_node(dl, case_id=case_id, seed=False)

        assert status == py_trees.common.Status.FAILURE
        assert dl.outbox_list() == []
        messages = [r.getMessage() for r in caplog.records]
        assert any(
            "names participant" in m and "CP-09-004" in m for m in messages
        )
        assert not any("EMB-18-003" in m for m in messages)

    @pytest.mark.spec("CP-09-004")
    @pytest.mark.spec("CP-01-004")
    def test_unreadable_report_is_sent_as_its_id_with_a_warning(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        """A report this store lacks arises only from a proposal that did not
        inline it (CP-01-004); the case is still made (ADR-0041 AC-2), so the
        Create is queued with the report's id and a WARNING, not refused."""
        dl = self._dl()
        case_id = "https://example.org/cases/c-unheld-report"
        report_id = "https://example.org/reports/unheld"
        dl.save(
            make(
                VulnerabilityCase,
                id_=case_id,
                attributed_to=_CASE_ACTOR_URI,
                vulnerability_reports=[report_id],
            )
        )

        with caplog.at_level(logging.WARNING):
            status = self._run_node(dl, case_id=case_id, seed=False)

        assert status == py_trees.common.Status.SUCCESS
        assert _queued_create(dl)["object"]["vulnerabilityReports"] == [
            report_id
        ]
        assert any(
            r.levelno == logging.WARNING
            and report_id in r.getMessage()
            and "CP-01-004" in r.getMessage()
            for r in caplog.records
        )

    def test_the_create_uses_case_id_as_context(self) -> None:
        """AC-1 (ADR-0045): Create(VulnerabilityCase) carries context=case_uri.

        CP-05-003 requires context = case URI for inbox deferral routing.  The
        old assignment (context = Accept URI) caused a bootstrap deadlock.
        """
        dl = self._dl()
        case_id = "https://example.org/cases/c-field-test"
        accept_id = "https://example.org/activities/accept-field-test"
        self._run_node(dl, case_id=case_id, accept_id=accept_id)
        body = _queued_create(dl)
        assert body.get("context") == case_id, (
            "context MUST be the case URI (CP-05-003, ADR-0045); "
            f"got {body.get('context')!r}"
        )
        assert body.get("inReplyTo") == accept_id, (
            "inReplyTo MUST be the Accept URI (CP-05-003, ADR-0045); "
            f"got {body.get('inReplyTo')!r}"
        )

    @pytest.mark.spec("ARCH-20-001")
    def test_the_create_is_the_ports_rendering(self) -> None:
        """The queued body is the port's AS2 rendering, not a core dump.

        ``@context`` comes only from a by-alias dump of a ``CoreObject``, and the
        rendering is JSON-mode, so both mark the body as the port's.  It must
        also revalidate to the activity that was queued, once the outbox's
        proof is set aside as the parser sets it aside (MV-11-003).
        """
        from vultron.core.models.activity import VultronCreateCaseActivity

        dl = self._dl()
        case_id = "https://example.org/cases/c-render"
        self._run_node(dl, case_id=case_id)
        body = _queued_create(dl)
        assert "@context" in body
        assert isinstance(body.get("published"), str)
        assert "proof" in body
        activity = VultronCreateCaseActivity.model_validate(
            with_times(
                VultronCreateCaseActivity,
                without_proofs(body),
            )
        )
        assert activity.context == case_id
        assert activity.actor == _CASE_ACTOR_URI

    @pytest.mark.spec("CBT-01-010")
    @pytest.mark.spec("CM-22-006")
    @pytest.mark.spec("CM-14-011")
    def test_case_manager_create_is_addressed_to_the_owner_only(self) -> None:
        """The CASE_MANAGER's Create goes to the report receiver alone.

        The receiver introduces the CASE_MANAGER to the reporter (ADR-0132).
        """
        from vultron.enums.roles import CVDRole

        dl = self._dl()
        case_id = "https://example.org/cases/c-owner-only"
        case = make(
            VulnerabilityCase, id_=case_id, attributed_to=_CASE_ACTOR_URI
        )
        reporter = "https://example.org/actors/reporter-owner-only"
        participant = make(
            CaseParticipant,
            id_=f"{reporter}/participant",
            attributed_to=reporter,
            context=case_id,
            case_roles=[CVDRole.REPORTER],
        )
        case.add_participant(participant)
        dl.save(participant)
        dl.save(case)

        status = self._run_node(dl, case_id=case_id, seed=False)

        assert status == py_trees.common.Status.SUCCESS
        assert _queued_create(dl)["to"] == [_VENDOR_URI]

    def test_fails_when_case_id_missing(self) -> None:
        """FAILURE returned when case_id is absent from blackboard."""
        dl = self._dl()
        status = self._run_node(dl, case_id=None)
        assert status == py_trees.common.Status.FAILURE
        assert dl.outbox_list() == []

    def test_fails_when_accept_activity_id_missing(self) -> None:
        """FAILURE returned when accept_activity_id is absent from blackboard."""
        dl = self._dl()
        status = self._run_node(dl, accept_id=None)
        assert status == py_trees.common.Status.FAILURE
        assert dl.outbox_list() == []

    def test_fails_when_the_create_cannot_be_built(self) -> None:
        """FAILURE returned when the adapter refuses the prepared Create."""
        dl = self._dl()
        with patch.object(
            TriggerActivityAdapter,
            "emit_prepared_create_case",
            side_effect=VultronActivityConstructionError("refused"),
        ):
            status = self._run_node(dl)
        assert status == py_trees.common.Status.FAILURE
        assert dl.outbox_list() == []

    def test_fails_when_the_case_is_not_stored(self) -> None:
        """The CaseActor created the case upstream, so a missing one fails
        the node rather than being skipped (ADR-0087)."""
        dl = self._dl()
        assert self._run_node(dl, seed=False) == py_trees.common.Status.FAILURE
        assert dl.outbox_list() == []

    def test_fails_without_a_trigger_activity_port(self) -> None:
        """With no port to build the Create through, nothing is queued."""
        dl = self._dl()
        status = self._run_node(dl, with_factory=False)
        assert status == py_trees.common.Status.FAILURE
        assert dl.outbox_list() == []

    def test_fails_when_the_outbox_refuses_the_create(self) -> None:
        """An enqueue failure fails the node, so the creation act rolls
        back instead of committing an Accept with no Create (ADR-0146)."""
        dl = self._dl()
        with patch.object(
            dl, "outbox_append", side_effect=RuntimeError("queue down")
        ):
            status = self._run_node(dl)
        assert status == py_trees.common.Status.FAILURE
        assert dl.outbox_list() == []


class _FailFirstCreateEmitter:
    """An emitter whose first attempt to deliver the Create fails."""

    def __init__(self) -> None:
        self.create_attempts = 0
        self.delivered: list[str] = []

    async def emit(
        self,
        activity_id: str,
        json_body: str,
        recipients: list[str],
        inboxes: Mapping[str, str] | None = None,
    ) -> None:
        if activity_id == _CREATE_ID:
            self.create_attempts += 1
            if self.create_attempts == 1:
                raise RuntimeError("recipient unreachable")
        self.delivered.append(activity_id)


@pytest.mark.spec("CP-05-005")
class TestCreateCaseProposalReceivedBTCreateWiring:
    """End-to-end queueing and delivery of the Create via the full BT tree."""

    def _make_event(
        self, make_payload: MakePayload
    ) -> CreateCaseProposalReceivedEvent:
        """Build a CreateCaseProposalReceivedEvent for the full tree."""
        from vultron.wire.as2.vocab.base.objects.activities.transitive import (
            as_Create,
        )

        proposal = _make_proposal()
        activity = make(
            as_Create,
            actor=_vendor_profile(),
            object_=proposal,
            to=[_CASE_ACTOR_URI],
        )
        event = make_payload(activity)
        return event.model_copy(update={"receiving_actor_id": _CASE_ACTOR_URI})

    def _execute(
        self, dl: SqliteDataLayer, make_payload: MakePayload
    ) -> HandlerResult:
        from vultron.core.use_cases.received.case_proposal import (
            CreateCaseProposalReceivedUseCase,
        )

        return run_in_act(
            CreateCaseProposalReceivedUseCase(
                dl,
                self._make_event(make_payload),
                wire_render_port=As2WireRenderAdapter(),
                trigger_activity=TriggerActivityAdapter(dl),
                sync_port=SyncActivityAdapter(dl),
            )
        )

    def test_full_success_queues_the_create(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """The committed act leaves the Create in the durable outbox."""
        dl = SqliteDataLayer("sqlite:///:memory:", actor_id=_CASE_ACTOR_URI)
        self._execute(dl, make_payload)
        assert _queued_create(dl)["context"] == _as_id(
            dl.list_objects("VulnerabilityCase")[0]
        )

    @pytest.mark.spec("OX-13-001")
    @pytest.mark.spec("CP-05-011")
    def test_a_failed_first_delivery_of_the_create_is_retried_by_the_outbox(
        self, make_payload: Callable[..., Any], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """AC-5 (#5013): after the commit the outbox, not a marker, retries.

        The creation act commits with the Create queued.  The first attempt
        to deliver it fails; the outbox keeps the row and retries it, and the
        Create is delivered, with no other record involved.
        """
        from vultron.core.models.actor import VultronService

        dl = SqliteDataLayer("sqlite:///:memory:", actor_id=_CASE_ACTOR_URI)
        self._execute(dl, make_payload)
        assert _CREATE_ID in dl.outbox_list()
        # The drain resolves the actor whose outbox it is.
        dl.save(make(VultronService, id_=_CASE_ACTOR_URI))

        async def no_sleep(_seconds: float) -> None:
            return None

        monkeypatch.setattr(asyncio, "sleep", no_sleep)
        emitter = _FailFirstCreateEmitter()

        asyncio.run(oh.outbox_handler(_CASE_ACTOR_URI, dl, emitter=emitter))

        assert emitter.create_attempts == 2
        assert _CREATE_ID in emitter.delivered
        assert _CREATE_ID not in dl.outbox_list()
        assert dl.dead_letter_list() == []

    @pytest.mark.spec("CLP-07-013")
    def test_a_failed_create_emit_rolls_back_the_accept(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """A ``Create`` that cannot be queued leaves no ``Accept`` behind.

        The creation is one act (ADR-0146): the ``Accept`` and the case roll
        back with the failed emit, so an ``Accept`` is never sent without its
        ``Create`` and a redelivery starts afresh.
        """
        dl = SqliteDataLayer("sqlite:///:memory:", actor_id=_CASE_ACTOR_URI)

        with patch.object(
            EmitCreateVulnerabilityCaseNode,
            "update",
            return_value=py_trees.common.Status.FAILURE,
        ):
            self._execute(dl, make_payload)

        assert dl.outbox_list() == []
        assert dl.list_objects("VulnerabilityCase") == []


# ---------------------------------------------------------------------------
# ADR-0041 native-initialization tests (AC-1 through AC-6)
# ---------------------------------------------------------------------------

_REPORT_URI = "https://example.org/reports/r-001"
_REPORTER_URI = "https://example.org/actors/reporter-01"


def _make_full_event(
    make_payload: MakePayload,
    *,
    report_id: str | None = _REPORT_URI,
    actor: str | CoreActor | None = None,
    proposer_case_roles: list | None = None,
) -> CreateCaseProposalReceivedEvent:
    """Build a CreateCaseProposalReceivedEvent with an optional report URI.

    ``actor`` is the Create's ``actor``: the proposing actor's full profile
    inline, without a policy, by default (CP-01-010); a URI to exercise the
    refusal of a reference.  ``proposer_case_roles`` is what the proposal
    states as the proposer's own roles (CP-01-011).
    """
    if actor is None:
        actor = _vendor_profile()
    from vultron.wire.as2.vocab.base.objects.activities.transitive import (
        as_Create,
    )

    proposal = make(
        as_CaseProposal,
        id_=_PROPOSAL_URI,
        attributed_to=_VENDOR_URI,
        object_=report_id or "https://example.org/reports/none",
        target=_CASE_ACTOR_URI,
        proposer_case_roles=proposer_case_roles or [],
    )
    activity = make(
        as_Create,
        actor=actor,
        object_=proposal,
        to=[_CASE_ACTOR_URI],
    )
    event = make_payload(activity)
    return event.model_copy(update={"receiving_actor_id": _CASE_ACTOR_URI})


def _assert_nothing_of_the_case_is_left(dl: SqliteDataLayer) -> None:
    """The store keeps nothing a rolled-back creation wrote (CLP-07-013).

    The report seeded before the run was not the creation's write.
    """
    for table in (
        "VulnerabilityCase",
        "CaseParticipant",
        "ParticipantStatus",
        "CaseStatus",
        "EmbargoEvent",
        "CaseLedgerEntry",
        "Create",
    ):
        assert dl.list_objects(table) == [], table
    assert dl.outbox_list() == []
    assert dl.read(_REPORT_URI) is not None


def _seed_report(dl: SqliteDataLayer) -> None:
    """Store a VulnerabilityReport attributed to the reporter."""
    from vultron.core.models.report import VulnerabilityReport

    # ensure VulnerabilityReport is in the vocabulary registry
    from vultron.wire.as2.vocab.objects.vulnerability_report import (  # noqa: F401
        as_VulnerabilityReport,
    )

    report = make(
        VulnerabilityReport, id_=_REPORT_URI, attributed_to=_REPORTER_URI
    )
    dl.save(report)


def _seeded_store() -> SqliteDataLayer:
    """The CASE_MANAGER's store, holding the report the proposal names."""
    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=_CASE_ACTOR_URI)
    _seed_report(dl)
    return dl


def _run_full_bt(
    make_payload: MakePayload,
    dl: SqliteDataLayer,
    actor_config: ActorConfig | None = None,
    *,
    actor: str | CoreActor | None = None,
    proposer_case_roles: list | None = None,
) -> HandlerResult:
    from vultron.core.use_cases.received.case_proposal import (
        CreateCaseProposalReceivedUseCase,
    )

    event = _make_full_event(
        make_payload, actor=actor, proposer_case_roles=proposer_case_roles
    )
    return run_in_act(
        CreateCaseProposalReceivedUseCase(
            dl,
            event,
            actor_config=actor_config,
            wire_render_port=As2WireRenderAdapter(),
            trigger_activity=TriggerActivityAdapter(dl),
            sync_port=SyncActivityAdapter(dl),
        )
    )


def _owner_roles(dl: SqliteDataLayer) -> list:
    """Return the CVD roles of the proposing actor's participant record."""
    from vultron.core.models.case import VulnerabilityCase

    cases = list(dl.list_objects("VulnerabilityCase"))
    assert cases
    case = cases[0]
    assert isinstance(case, VulnerabilityCase)
    participant_id = case.actor_participant_index.get(_VENDOR_URI)
    assert participant_id is not None
    participant = dl.read(participant_id)
    assert participant is not None
    return list(getattr(participant, "case_roles", []))


@pytest.mark.spec("CP-09-001")
@pytest.mark.spec("CP-09-002")
@pytest.mark.spec("CM-14-009")
@pytest.mark.spec("CBT-01-003")
@pytest.mark.spec("CBT-01-013")
class TestADR0041OwnerParticipant:
    """ADR-0041 AC-1: report receiver added as CASE_OWNER at RM.RECEIVED.

    Also the live home of CM-14-009 (case initialization creates the
    case-owner ``CaseParticipant`` with ``RM.RECEIVED`` and
    ``CVDRole.CASE_OWNER``) after #4353 deleted the orphaned
    ``CreateCaseOwnerParticipant`` composite that formerly carried the marker.
    """

    def test_owner_participant_created(
        self, make_payload: Callable[..., Any]
    ) -> None:
        from vultron.core.models.case import VulnerabilityCase

        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id=_CASE_ACTOR_URI,
        )
        _seed_report(dl)
        _run_full_bt(make_payload, dl)

        # Find the created case
        cases = list(dl.list_objects("VulnerabilityCase"))
        assert cases, "At least one VulnerabilityCase must exist"
        case = cases[0]
        assert isinstance(case, VulnerabilityCase)
        assert _VENDOR_URI in case.actor_participant_index, (
            "The report receiver must be in actor_participant_index as CASE_OWNER (AC-1)"
        )

    def test_owner_participant_rm_received(
        self, make_payload: Callable[..., Any]
    ) -> None:
        from vultron.core.models.case import VulnerabilityCase
        from vultron.core.states.rm import RM

        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id=_CASE_ACTOR_URI,
        )
        _seed_report(dl)
        _run_full_bt(make_payload, dl)

        cases = list(dl.list_objects("VulnerabilityCase"))
        assert cases
        case = cases[0]
        assert isinstance(case, VulnerabilityCase)

        participant_id = case.actor_participant_index.get(_VENDOR_URI)
        assert participant_id is not None, "Owner participant must exist"
        participant = dl.read(participant_id)
        assert participant is not None, "Owner participant must be readable"
        statuses = getattr(participant, "participant_statuses", [])
        assert statuses, "Owner participant must have at least one status"
        rm_state = statuses[0].rm.state
        assert rm_state == RM.RECEIVED, (
            f"Owner must be at RM.RECEIVED, got {rm_state}"
        )

    def test_owner_has_case_owner_role(
        self, make_payload: Callable[..., Any]
    ) -> None:
        from vultron.core.models.case import VulnerabilityCase
        from vultron.enums.roles import CVDRole

        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id=_CASE_ACTOR_URI,
        )
        _seed_report(dl)
        _run_full_bt(make_payload, dl)

        cases = list(dl.list_objects("VulnerabilityCase"))
        assert cases
        case = cases[0]
        assert isinstance(case, VulnerabilityCase)

        participant_id = case.actor_participant_index.get(_VENDOR_URI)
        assert participant_id is not None
        participant = dl.read(participant_id)
        assert participant is not None
        roles = getattr(participant, "case_roles", [])
        assert CVDRole.CASE_OWNER in roles, (
            f"Owner must have CASE_OWNER role, got {roles}"
        )


def _object_type(activity: object) -> str | None:
    """Return the ``type`` of *activity*'s object, inline dict or model."""
    obj = getattr(activity, "object_", None)
    if isinstance(obj, dict):
        return obj.get("type")
    return getattr(obj, "type_", None)


def _run_proposal_to_case(
    make_payload: Callable[..., Any],
) -> tuple[SqliteDataLayer, VulnerabilityCase]:
    """Run the full proposal tree in the case actor's store; return the case."""
    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=_CASE_ACTOR_URI)
    _seed_report(dl)
    _run_full_bt(make_payload, dl)
    cases = list(dl.list_objects("VulnerabilityCase"))
    assert len(cases) == 1
    case = cases[0]
    assert isinstance(case, VulnerabilityCase)
    return dl, case


def _created_case_activity(
    dl: SqliteDataLayer,
) -> as_TransitiveActivity | VultronActivity:
    """Return the one queued ``Create(VulnerabilityCase)``."""
    creates = []
    for activity_id in dl.outbox_list():
        activity = dl.read(activity_id)
        if (
            getattr(activity, "type_", None) == "Create"
            and _object_type(activity) == "VulnerabilityCase"
        ):
            creates.append(activity)
    assert len(creates) == 1, (
        f"expected one Create(VulnerabilityCase), got {creates}"
    )
    return creates[0]


@pytest.mark.spec("CP-09-001")
@pytest.mark.spec("CM-02-008")
@pytest.mark.spec("CP-05-003")
class TestCP09001CaseAttributedToOwner:
    """The CASE_MANAGER creates the case; the proposer owns it."""

    def test_stored_case_is_attributed_to_the_proposing_actor(
        self, make_payload: Callable[..., Any]
    ) -> None:
        _, case = _run_proposal_to_case(make_payload)
        assert case.attributed_to == _VENDOR_URI
        assert case.attributed_to != _CASE_ACTOR_URI

    @pytest.mark.spec("CM-02-017")
    def test_owner_field_and_case_owner_participant_name_the_same_actor(
        self, make_payload: Callable[..., Any]
    ) -> None:
        from vultron.core.models.case_participant import CaseParticipant
        from vultron.enums.roles import CVDRole

        dl, case = _run_proposal_to_case(make_payload)
        participant = dl.read(case.actor_participant_index[_VENDOR_URI])
        assert isinstance(participant, CaseParticipant)
        assert CVDRole.CASE_OWNER in participant.case_roles

    @pytest.mark.spec("CP-09-006")
    def test_the_create_carries_the_participants_written_before_it(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """The participant records exist before the Create is emitted.

        The sealed Create carries the case as stored when it was queued, so
        the owner's and the reporter's records in it were written first.
        """
        dl, _case = _run_proposal_to_case(make_payload)
        carried = _queued_create(dl)["object"]["caseParticipants"]
        actors = {p["attributedTo"] for p in carried if isinstance(p, dict)}
        assert {_VENDOR_URI, _REPORTER_URI} <= actors, carried

    @pytest.mark.spec("CP-09-011")
    def test_create_is_by_the_case_manager_about_an_owner_attributed_case(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """AS2 carries authorship on the activity, ownership on the object."""
        dl, _case = _run_proposal_to_case(make_payload)
        create = _created_case_activity(dl)
        assert create.actor == _CASE_ACTOR_URI
        obj = create.object_
        attributed = (
            obj.get("attributedTo", obj.get("attributed_to"))
            if isinstance(obj, dict)
            else getattr(obj, "attributed_to", None)
        )
        assert attributed == _VENDOR_URI


@pytest.mark.spec("CLP-08-002")
@pytest.mark.spec("CP-09-001")
class TestCLP08002GenesisHashAnchoredToTheOwner:
    """The genesis hash names the owner on every creation path (#4067).

    The CaseActor is the owner's delegated proxy, so the case it creates from
    a ``CaseProposal`` hashes exactly as the case the owner would create
    itself, and the owner's replica keeps that hash rather than redoing it.
    """

    def test_proposal_path_hash_is_anchored_to_the_owner(
        self, make_payload: Callable[..., Any]
    ) -> None:
        from vultron.core.models.case_ledger import compute_genesis_hash

        _, case = _run_proposal_to_case(make_payload)
        assert case.published is not None
        assert case.genesis_hash == compute_genesis_hash(
            case_id=case.id_,
            created_at=case.published,
            owner_actor_id=_VENDOR_URI,
        )
        assert case.genesis_hash != compute_genesis_hash(
            case_id=case.id_,
            created_at=case.published,
            owner_actor_id=_CASE_ACTOR_URI,
        )

    def test_self_created_and_proposal_created_cases_agree(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """Same ``(case_id, created_at, owner)``, same hash, either creator."""
        _, case = _run_proposal_to_case(make_payload)
        self_created = make(
            VulnerabilityCase,
            id_=case.id_,
            published=case.published,
            attributed_to=_VENDOR_URI,
        )
        assert self_created.genesis_hash == case.genesis_hash

    @pytest.mark.parametrize("tamper", [False, True])
    def test_owner_replica_carries_the_sender_hash_unchanged(
        self, make_payload: Callable[..., Any], tamper: bool
    ) -> None:
        """The replica built from ``Create(VulnerabilityCase)`` is not rehashed.

        With ``tamper`` the sent hash is one the receiver would never derive
        (anchored to the CaseActor), so only a replica that carries the value
        as received can still hold it.
        """
        from vultron.adapters.outbox_sealed_body import read_sealed_body_dict
        from vultron.core.models.case_ledger import compute_genesis_hash
        from vultron.wire.as2.parser import parse_activity

        dl, case = _run_proposal_to_case(make_payload)
        assert case.published is not None
        # The body the owner is sent is the sealed one (OX-07-001).
        body = read_sealed_body_dict(dl, str(_created_case_activity(dl).id_))
        assert body is not None
        inline_case = body["object"]
        assert isinstance(inline_case, dict)
        sent = case.genesis_hash
        if tamper:
            sent = compute_genesis_hash(
                case_id=case.id_,
                created_at=case.published,
                owner_actor_id=_CASE_ACTOR_URI,
            )
            assert sent != case.genesis_hash
        inline_case["genesisHash"] = sent
        # The empty ledger's position names the genesis hash (CLP-08-004).
        inline_case["ledgerPosition"] = {"logIndex": -1, "entryHash": sent}
        # Altered after its outbox sealed it, so its author signs it again.
        event = received_event(parse_activity(resigned(body)), at=dl)
        replica = getattr(event, "object_", None)

        assert isinstance(replica, VulnerabilityCase)
        assert replica.attributed_to == _VENDOR_URI
        assert replica.genesis_hash == sent


@pytest.mark.spec("CM-21-002")
@pytest.mark.spec("CM-21-003")
def test_ownership_transfer_moves_the_owner_of_a_proposal_created_case(
    make_payload: Callable[..., Any],
) -> None:
    """A transfer rewrites ``attributed_to`` and moves CASE_OWNER with it.

    It strips CASE_OWNER from whoever ``attributed_to`` names, so the
    attribution must name the vendor; were it the CaseActor, the transfer
    would strip nobody and leave the vendor a second CASE_OWNER beside the new
    one (CM-21-001).
    """
    from test.core.behaviors.bt_harness import BTTestScenario
    from vultron.core.behaviors.case.nodes.ownership_transfer import (
        AcceptCaseOwnershipTransferNode,
    )
    from vultron.core.models.case_participant import CaseParticipant
    from vultron.enums.roles import CVDRole

    new_owner = "https://example.org/actors/coordinator"
    dl, case = _run_proposal_to_case(make_payload)
    coordinator = make(
        CaseParticipant,
        attributed_to=new_owner,
        context=case.id_,
        case_roles=[CVDRole.COORDINATOR],
    )
    # A seated participant holds a consent row for every register entry
    # (ADR-0122); the transfer's entries are announced to it.
    coordinator.write_uninvited_rows(case.register_embargo_ids)
    dl.create(coordinator)
    case.add_participant(coordinator)
    dl.save(case)

    result = BTTestScenario(actor_id=_CASE_ACTOR_URI, dl=dl).run(
        AcceptCaseOwnershipTransferNode(
            case_id=case.id_,
            new_owner_id=new_owner,
            cause_id="https://example.org/activities/accepted-offer",
        )
    )

    assert result.status.name == "SUCCESS"
    stored = dl.read(case.id_)
    assert isinstance(stored, VulnerabilityCase)
    assert stored.attributed_to == new_owner
    owners = {
        actor
        for actor, pid in stored.actor_participant_index.items()
        if CVDRole.CASE_OWNER in getattr(dl.read(pid), "case_roles", [])
    }
    assert owners == {new_owner}


def _proposed_case_with_open_revision(
    make_payload: Callable[..., Any],
) -> tuple[SqliteDataLayer, VulnerabilityCase, str]:
    """A case the CASE_MANAGER created from a proposal, with a revision open.

    Returns the CASE_MANAGER's store, the case, and the id of a proposed
    revision of the active embargo (EM.REVISE).
    """
    from datetime import datetime

    from vultron.core.models.embargo_event import EmbargoEvent
    from vultron.core.services.embargo_lifecycle import EmbargoLifecycle

    dl, case = _run_proposal_to_case(make_payload)
    assert case.active_embargo is not None
    revision = make(
        EmbargoEvent,
        end_time=datetime.now(UTC) + timedelta(days=200),
        context=case.id_,
    )
    dl.create(revision)
    EmbargoLifecycle(persistence=dl).propose_embargo(
        case_id=case.id_, embargo_id=revision.id_, actor_id=_VENDOR_URI
    )
    stored = dl.read(case.id_)
    assert isinstance(stored, VulnerabilityCase)
    assert stored.current_status.em.state == EM.REVISE
    return dl, stored, revision.id_


@pytest.mark.spec("CP-09-001")
@pytest.mark.spec("MSM-07-008")
@pytest.mark.spec("CM-02-008")
class TestOwnerChecksOnACaseTheCaseActorCreated:
    """Every check that reads ``attributed_to`` treats the CASE_OWNER as owner.

    The case actor created the case, but it is not the owner, so each check
    admits the CASE_OWNER and refuses the CASE_MANAGER acting as owner.
    """

    def test_owner_activating_a_revision_records_the_owners_agreement(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """activation.py, and pec_activation.py's owner agreement (ADR-0122)."""
        from vultron.core.services.embargo_lifecycle import EmbargoLifecycle

        dl, case, revision_id = _proposed_case_with_open_revision(make_payload)
        EmbargoLifecycle(persistence=dl).activate_embargo(
            accepted_at=ACT_AT,
            case_id=case.id_,
            embargo_id=revision_id,
            actor_id=_VENDOR_URI,
        )

        stored = dl.read(case.id_)
        assert isinstance(stored, VulnerabilityCase)
        assert stored.active_embargo_id == revision_id
        assert stored.current_status.em.state == EM.ACTIVE
        from vultron.core.models.case_participant import CaseParticipant

        owner = dl.read(stored.actor_participant_index[_VENDOR_URI])
        assert isinstance(owner, CaseParticipant)
        assert owner.is_signatory(revision_id)

    def test_case_actor_accepting_a_revision_only_consents(
        self, make_payload: Callable[..., Any]
    ) -> None:
        from vultron.core.services.embargo_lifecycle import EmbargoLifecycle

        dl, case, revision_id = _proposed_case_with_open_revision(make_payload)
        prior = case.active_embargo_id
        EmbargoLifecycle(persistence=dl).accept_embargo_invite(
            case_id=case.id_, embargo_id=revision_id, actor_id=_CASE_ACTOR_URI
        )

        stored = dl.read(case.id_)
        assert isinstance(stored, VulnerabilityCase)
        assert stored.active_embargo_id == prior
        assert stored.current_status.em.state == EM.REVISE

    @pytest.mark.spec("MSM-07-037")
    @pytest.mark.parametrize(
        ("decliner", "expected"),
        [(_VENDOR_URI, "FAILURE"), (_CASE_ACTOR_URI, "SUCCESS")],
    )
    def test_only_the_owners_decline_blocks_its_activation(
        self, make_payload: Callable[..., Any], decliner: str, expected: str
    ) -> None:
        """The owner's own decline blocks its activation; the case actor's not.

        An owner that declined accepts the invitation first, then activates
        (MSM-07-037, ADR-0180).  Another participant's decline is that
        participant's answer and refuses nothing.
        """
        from test.core.behaviors.bt_harness import BTTestScenario
        from vultron.core.behaviors.act_key_scope import with_act_keys
        from vultron.core.behaviors.act_keys import CASE_ID, EMBARGO_ID
        from vultron.core.behaviors.embargo.nodes import (
            OwnerMayActivateEmbargoNode,
        )
        from vultron.core.models.case_participant import CaseParticipant
        from vultron.core.states.participant_embargo_consent import (
            PEC_Trigger,
        )

        dl, case, revision_id = _proposed_case_with_open_revision(make_payload)
        stored = dl.read(case.id_)
        assert isinstance(stored, VulnerabilityCase)
        record = dl.read(stored.actor_participant_index[decliner])
        assert isinstance(record, CaseParticipant)
        record.apply_pec_transition(
            revision_id,
            PEC_Trigger.DECLINE,
            entry_status=stored.embargo_register_status(revision_id),
        )
        dl.save(record)
        scenario = BTTestScenario(actor_id=_CASE_ACTOR_URI, dl=dl)

        result = scenario.run(
            with_act_keys(
                OwnerMayActivateEmbargoNode(),
                {CASE_ID: case.id_, EMBARGO_ID: revision_id},
            )
        )

        assert result.status.name == expected

    @pytest.mark.parametrize(
        ("sender", "expected"),
        [(_VENDOR_URI, "SUCCESS"), (_CASE_ACTOR_URI, "FAILURE")],
    )
    def test_only_the_owner_may_decide_a_revision(
        self, make_payload: Callable[..., Any], sender: str, expected: str
    ) -> None:
        """The owner-decision trees' sender guard admits the CASE_OWNER only."""
        from test.core.behaviors.bt_harness import BTTestScenario
        from vultron.core.behaviors.sender_entitlement import (
            SenderIsCaseOwnerNode,
        )

        dl, case, _revision_id = _proposed_case_with_open_revision(
            make_payload
        )
        scenario = BTTestScenario(actor_id=_CASE_ACTOR_URI, dl=dl)

        result = scenario.run(
            with_act_keys(
                SenderIsCaseOwnerNode(),
                {CASE_KEY: case.id_, SENDER_KEY: sender},
            )
        )

        assert result.status.name == expected


@pytest.mark.spec("CP-09-007")
@pytest.mark.spec("CP-09-008")
@pytest.mark.spec("CP-01-011")
class TestOwnerRolesComeFromTheProposal:
    """The owner's non-CASE_OWNER roles are the ones its proposal states.

    The proposer copies them from its own ``ActorConfig.default_case_roles``
    (CFG-07-002) onto ``proposerCaseRoles`` (CP-01-011, CP-01-013,
    ADR-0133).  The CaseActor used to read its *own* configuration instead,
    which was the receiver's only while the two shared a container; on the
    dedicated case-actor container a Vendor was seated as ``CASE_OWNER``
    alone and its fix-readiness report was refused (#1876).

    Regression guard, too: the node once hard-coded ``[CASE_OWNER, VENDOR]``,
    which mislabelled a coordinator as a vendor (rccv-extension M6/M7).
    """

    @staticmethod
    def _dl() -> SqliteDataLayer:
        return _seeded_store()

    def test_vendor_proposal_yields_vendor_role(
        self, make_payload: Callable[..., Any]
    ) -> None:
        from vultron.enums.roles import CVDRole

        dl = self._dl()
        _run_full_bt(make_payload, dl, proposer_case_roles=[CVDRole.VENDOR])

        roles = _owner_roles(dl)
        assert CVDRole.CASE_OWNER in roles
        assert CVDRole.VENDOR in roles

    def test_coordinator_proposal_does_not_yield_vendor_role(
        self, make_payload: Callable[..., Any]
    ) -> None:
        from vultron.enums.roles import CVDRole

        dl = self._dl()
        _run_full_bt(
            make_payload, dl, proposer_case_roles=[CVDRole.COORDINATOR]
        )

        roles = _owner_roles(dl)
        assert CVDRole.CASE_OWNER in roles
        assert CVDRole.COORDINATOR in roles
        assert CVDRole.VENDOR not in roles, (
            f"a coordinator must not be labelled VENDOR, got {roles}"
        )

    def test_case_actor_config_does_not_supply_owner_roles(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """The CaseActor's own configuration says nothing about the proposer."""
        from vultron.config.actor import ActorConfig
        from vultron.enums.roles import CVDRole

        dl = self._dl()
        _run_full_bt(
            make_payload,
            dl,
            actor_config=ActorConfig(default_case_roles=[CVDRole.VENDOR]),
            proposer_case_roles=[CVDRole.COORDINATOR],
        )

        roles = _owner_roles(dl)
        assert CVDRole.VENDOR not in roles, (
            f"the CaseActor's config leaked into the owner's roles: {roles}"
        )
        assert CVDRole.COORDINATOR in roles

    def test_no_stated_roles_yields_case_owner_only(
        self, make_payload: Callable[..., Any]
    ) -> None:
        from vultron.enums.roles import CVDRole

        dl = self._dl()
        _run_full_bt(make_payload, dl)

        roles = _owner_roles(dl)
        assert roles == [CVDRole.CASE_OWNER]


@pytest.mark.spec("CBT-01-008")
@pytest.mark.spec("CBT-01-009")
@pytest.mark.spec("CP-09-006")
class TestADR0041ReporterParticipant:
    """ADR-0041 AC-2: reporter added as REPORTER at RM.ACCEPTED."""

    def test_reporter_participant_created(
        self, make_payload: Callable[..., Any]
    ) -> None:
        from vultron.core.models.case import VulnerabilityCase

        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id=_CASE_ACTOR_URI,
        )
        _seed_report(dl)
        _run_full_bt(make_payload, dl)

        cases = list(dl.list_objects("VulnerabilityCase"))
        assert cases
        case = cases[0]
        assert isinstance(case, VulnerabilityCase)
        assert _REPORTER_URI in case.actor_participant_index, (
            "Reporter must be in actor_participant_index (AC-2)"
        )

    @pytest.mark.spec("CM-14-012")
    @pytest.mark.spec("CBT-01-018")
    def test_reporter_participant_rm_accepted(
        self, make_payload: Callable[..., Any]
    ) -> None:
        from vultron.core.models.case import VulnerabilityCase
        from vultron.core.models.case_participant import CaseParticipant
        from vultron.core.states.rm import RM
        from vultron.enums.roles import CVDRole

        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id=_CASE_ACTOR_URI,
        )
        _seed_report(dl)
        _run_full_bt(make_payload, dl)

        cases = list(dl.list_objects("VulnerabilityCase"))
        assert cases
        case = cases[0]
        assert isinstance(case, VulnerabilityCase)

        participant_id = case.actor_participant_index.get(_REPORTER_URI)
        assert participant_id is not None
        participant = dl.read(participant_id)
        assert participant is not None
        statuses = getattr(participant, "participant_statuses", [])
        assert statuses, "Reporter participant must have at least one status"
        rm_state = statuses[0].rm.state
        assert rm_state == RM.ACCEPTED, (
            f"Reporter must be at RM.ACCEPTED, got {rm_state}"
        )
        assert isinstance(participant, CaseParticipant)
        assert CVDRole.REPORTER in participant.case_roles, (
            "Reporter must carry the REPORTER role (CM-14-012)"
        )

    def test_no_reporter_when_report_absent(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """AC-2 graceful degradation: no reporter if report not in DataLayer."""
        from vultron.core.models.case import VulnerabilityCase

        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id=_CASE_ACTOR_URI,
        )
        # Deliberately NOT seeding the report
        _run_full_bt(make_payload, dl)

        cases = list(dl.list_objects("VulnerabilityCase"))
        assert cases, "Case must still be created even without a seeded report"
        case = cases[0]
        assert isinstance(case, VulnerabilityCase)
        # Owner participant must still be present even without the reporter
        assert _VENDOR_URI in case.actor_participant_index


@pytest.mark.spec("CP-09-003")
class TestADR0041EmbargoInit:
    """ADR-0041 AC-3: default embargo initialized."""

    def test_active_embargo_set(
        self, make_payload: Callable[..., Any]
    ) -> None:
        from vultron.core.models.case import VulnerabilityCase

        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id=_CASE_ACTOR_URI,
        )
        _seed_report(dl)
        _run_full_bt(make_payload, dl)

        cases = list(dl.list_objects("VulnerabilityCase"))
        assert cases
        case = cases[0]
        assert isinstance(case, VulnerabilityCase)
        assert case.active_embargo is not None, (
            "Case must have an active embargo after initialization (AC-3)"
        )

    def test_embargo_event_stored(
        self, make_payload: Callable[..., Any]
    ) -> None:
        from vultron.core.models.case import VulnerabilityCase
        from vultron.core.models.embargo_event import EmbargoEvent

        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id=_CASE_ACTOR_URI,
        )
        _seed_report(dl)
        _run_full_bt(make_payload, dl)

        cases = list(dl.list_objects("VulnerabilityCase"))
        assert cases
        case = cases[0]
        assert isinstance(case, VulnerabilityCase)

        embargo_id = case.active_embargo_id
        assert embargo_id is not None
        embargo_obj = dl.read(embargo_id)
        assert isinstance(embargo_obj, EmbargoEvent), (
            "EmbargoEvent must be stored in DataLayer (AC-3)"
        )

    @pytest.mark.spec("EP-04-005")
    @pytest.mark.spec("VP-07-001")
    def test_configured_protocol_default_sets_the_embargo_end(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """The tree hands ``actor_config`` to the embargo subtree (EP-04-005)."""
        from datetime import datetime, timedelta

        from vultron.config.actor import ActorConfig
        from vultron.core.models.case import VulnerabilityCase
        from vultron.core.models.embargo_event import EmbargoEvent

        dl = SqliteDataLayer("sqlite:///:memory:", actor_id=_CASE_ACTOR_URI)
        _seed_report(dl)
        configured = timedelta(days=5)
        before = datetime.now(tz=UTC)
        _run_full_bt(
            make_payload,
            dl,
            actor_config=ActorConfig(
                protocol_default_embargo_duration=configured
            ),
        )
        after = datetime.now(tz=UTC)

        case = next(iter(dl.list_objects("VulnerabilityCase")))
        assert isinstance(case, VulnerabilityCase)
        assert case.active_embargo_id is not None
        embargo = dl.read(case.active_embargo_id)
        assert isinstance(embargo, EmbargoEvent)
        assert embargo.end_time is not None
        slack = timedelta(seconds=1)
        assert (
            before + configured - slack
            <= embargo.end_time
            <= after + configured + slack
        )

    @pytest.mark.spec("CP-01-009")
    @pytest.mark.spec("CP-01-016")
    @pytest.mark.spec("EP-04-001")
    def test_inline_actor_profile_policy_is_the_actor_default(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """The inline ``actor`` profile's policy is the actor default (CP-01-009).

        The proposing actor's profile travels inline as the Create's ``actor``,
        carrying its embargo policy. With no sender proposal, that policy is
        the CASE_OWNER's actor default (EP-04-002), so the embargo the tree
        activates ends ``preferred_duration`` from now rather than at the
        protocol default.
        """
        from datetime import datetime

        from vultron.config.actor import ActorConfig
        from vultron.core.models.actor import VultronOrganization
        from vultron.core.models.embargo_event import EmbargoEvent
        from vultron.core.models.embargo_policy import EmbargoPolicy

        policy_duration = timedelta(days=3)
        protocol_default = timedelta(days=5)
        profile = make(
            VultronOrganization,
            id_=_VENDOR_URI,
            embargo_policy=make(
                EmbargoPolicy,
                attributed_to=_VENDOR_URI,
                preferred_duration=policy_duration,
            ),
        )

        dl = SqliteDataLayer("sqlite:///:memory:", actor_id=_CASE_ACTOR_URI)
        _seed_report(dl)
        before = datetime.now(tz=UTC)
        _run_full_bt(
            make_payload,
            dl,
            actor_config=ActorConfig(
                protocol_default_embargo_duration=protocol_default
            ),
            actor=profile,
        )
        after = datetime.now(tz=UTC)

        case = next(iter(dl.list_objects("VulnerabilityCase")))
        assert isinstance(case, VulnerabilityCase)
        # The actor default applies with no sender proposal: ACTIVE, never
        # PROPOSED (EP-04-001).
        assert case.em_state == EM.ACTIVE
        assert case.active_embargo_id is not None
        embargo = dl.read(case.active_embargo_id)
        assert isinstance(embargo, EmbargoEvent)
        assert embargo.end_time is not None
        slack = timedelta(seconds=1)
        assert (
            before + policy_duration - slack
            <= embargo.end_time
            <= after + policy_duration + slack
        ), "the actor default must come from the inline profile's policy"

    @pytest.mark.spec("CP-01-009")
    @pytest.mark.spec("CP-01-018")
    @pytest.mark.spec("AKM-05-015")
    def test_a_profile_named_by_reference_and_not_fetched_is_refused(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """A profile id still on the event at dispatch is a fetch that failed:
        no actor default can be read, so the proposal is refused and no case
        is created."""
        dl = SqliteDataLayer("sqlite:///:memory:", actor_id=_CASE_ACTOR_URI)
        _seed_report(dl)

        result = _run_full_bt(make_payload, dl, actor=_VENDOR_URI)

        assert result.disposition is HandlerDisposition.REFUSED
        assert result.reason is not None
        assert "could not be fetched" in result.reason
        assert list(dl.list_objects("VulnerabilityCase")) == []

    @pytest.mark.spec("CP-01-016")
    @pytest.mark.spec("PCR-01-004")
    def test_a_policy_in_the_case_managers_store_is_not_the_actor_default(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """A record of the owner's profile in the CASE_MANAGER's own store —
        with a policy the inline profile does not carry — is never read."""
        from vultron.config.actor import ActorConfig
        from vultron.core.models.embargo_event import EmbargoEvent

        protocol_default = timedelta(days=5)
        dl = SqliteDataLayer("sqlite:///:memory:", actor_id=_CASE_ACTOR_URI)
        _seed_report(dl)
        dl.save(_vendor_profile(timedelta(days=3)))
        before = datetime.now(tz=UTC)
        _run_full_bt(
            make_payload,
            dl,
            actor_config=ActorConfig(
                protocol_default_embargo_duration=protocol_default
            ),
            actor=_vendor_profile(),
        )
        after = datetime.now(tz=UTC)

        case = next(iter(dl.list_objects("VulnerabilityCase")))
        assert isinstance(case, VulnerabilityCase)
        embargo = dl.read(case.active_embargo_id or "")
        assert isinstance(embargo, EmbargoEvent)
        slack = timedelta(seconds=1)
        assert (
            before + protocol_default - slack
            <= embargo.end_time
            <= after + protocol_default + slack
        )

    @pytest.mark.spec("CP-01-017")
    def test_a_policy_on_one_proposal_is_not_the_default_for_the_next(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """Three proposals from the same vendor carry different policies: each
        case takes its own proposal's policy — the shorter earlier one does
        not win for the longer later one, and the last, with none, takes the
        protocol default — so no profile is retained (AC-4)."""
        from vultron.config.actor import ActorConfig
        from vultron.core.models.embargo_event import EmbargoEvent
        from vultron.core.models.report import VulnerabilityReport
        from vultron.core.use_cases.received.case_proposal import (
            CreateCaseProposalReceivedUseCase,
        )
        from vultron.wire.as2.vocab.base.objects.activities.transitive import (
            as_Create,
        )

        config = ActorConfig(
            protocol_default_embargo_duration=timedelta(days=5)
        )
        dl = SqliteDataLayer("sqlite:///:memory:", actor_id=_CASE_ACTOR_URI)
        report_ids = (
            _REPORT_URI,
            "https://example.org/reports/r-002",
            "https://example.org/reports/r-003",
        )
        for report_id in report_ids:
            dl.save(
                make(
                    VulnerabilityReport,
                    id_=report_id,
                    attributed_to=_REPORTER_URI,
                )
            )

        expected: dict[str, timedelta] = {}
        for index, (report_id, policy) in enumerate(
            zip(
                report_ids,
                (timedelta(days=3), timedelta(days=20), None),
                strict=True,
            )
        ):
            activity = make(
                as_Create,
                actor=_vendor_profile(policy),
                object_=make(
                    as_CaseProposal,
                    id_=f"{_PROPOSAL_URI}-{index}",
                    attributed_to=_VENDOR_URI,
                    object_=report_id,
                    target=_CASE_ACTOR_URI,
                ),
                to=[_CASE_ACTOR_URI],
            )
            event = make_payload(activity, at=dl).model_copy(
                update={"receiving_actor_id": _CASE_ACTOR_URI}
            )
            run_in_act(
                CreateCaseProposalReceivedUseCase(
                    dl,
                    event,
                    actor_config=config,
                    wire_render_port=As2WireRenderAdapter(),
                    trigger_activity=TriggerActivityAdapter(dl),
                    sync_port=SyncActivityAdapter(dl),
                )
            )
            expected[report_id] = policy or timedelta(days=5)

        slack = timedelta(minutes=1)
        now = datetime.now(tz=UTC)
        cases = [
            c
            for c in dl.list_objects("VulnerabilityCase")
            if isinstance(c, VulnerabilityCase)
        ]
        assert len(cases) == 3
        for case in cases:
            (report_id,) = [
                r
                for r in report_ids
                if r in [str(x) for x in case.vulnerability_reports]
            ]
            embargo = dl.read(case.active_embargo_id or "")
            assert isinstance(embargo, EmbargoEvent)
            assert abs(embargo.end_time - (now + expected[report_id])) < slack

    @pytest.mark.spec("EP-04-008")
    @pytest.mark.spec("EP-04-020")
    def test_ineligible_case_is_created_without_an_embargo(
        self, make_payload: Callable[..., Any], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """P/X/A refusal: case created at EM.NONE, no embargo, tree succeeds."""
        from vultron.core.models.case import VulnerabilityCase
        from vultron.core.services.embargo_lifecycle import EmbargoLifecycle
        from vultron.core.states.em import EM
        from vultron.errors import VultronInvalidStateTransitionError

        def _pxa_set(self: EmbargoLifecycle, **_: object) -> Never:
            raise VultronInvalidStateTransitionError("P/X/A is set")

        monkeypatch.setattr(
            EmbargoLifecycle, "assert_embargo_eligible", _pxa_set
        )
        dl = SqliteDataLayer("sqlite:///:memory:", actor_id=_CASE_ACTOR_URI)
        _seed_report(dl)
        _run_full_bt(make_payload, dl)

        case = next(iter(dl.list_objects("VulnerabilityCase")))
        assert isinstance(case, VulnerabilityCase)
        assert case.active_embargo is None
        assert case.current_status.em.state == EM.NONE
        assert list(dl.list_objects("EmbargoEvent")) == []

    def test_vendor_owner_seeded_as_signatory(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """CM-13: vendor (CASE_OWNER) is a signatory of the active embargo.

        ``InitializeDefaultEmbargoNode``'s ``InitializeCreationEmbargoNode``
        is the one path that seeds it: it reads the owner from the case's
        ``attributed_to`` (CP-09-001), not from the executing CaseActor, which
        is not a participant here and once left an ACTIVE embargo with no
        signatory.
        """
        from vultron.core.models.case import VulnerabilityCase
        from vultron.core.models.case_participant import CaseParticipant

        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id=_CASE_ACTOR_URI,
        )
        _seed_report(dl)
        _run_full_bt(make_payload, dl)

        cases = list(dl.list_objects("VulnerabilityCase"))
        assert cases
        case = cases[0]
        assert isinstance(case, VulnerabilityCase)
        assert case.active_embargo is not None

        vendor_pid = case.actor_participant_index.get(_VENDOR_URI)
        assert vendor_pid, "vendor must have a participant entry"
        vendor_participant = dl.read(vendor_pid)
        assert isinstance(vendor_participant, CaseParticipant)
        assert vendor_participant.is_signatory(case.active_embargo_id), (
            "Vendor (CASE_OWNER) must be seeded with an AGREED row for the"
            " active embargo at case creation (CM-13)"
        )


class TestCM14005ReporterSignatory:
    """CM-14-005: reporter seeded as embargo signatory at case initialization."""

    def _get_reporter_participant(
        self, dl: SqliteDataLayer
    ) -> (
        tuple[None, VulnerabilityCase]
        | tuple[CaseParticipant, VulnerabilityCase]
    ):
        from vultron.core.models.case import VulnerabilityCase
        from vultron.core.models.case_participant import CaseParticipant

        cases = list(dl.list_objects("VulnerabilityCase"))
        assert cases
        case = cases[0]
        assert isinstance(case, VulnerabilityCase)
        participant_id = case.actor_participant_index.get(_REPORTER_URI)
        if participant_id is None:
            return None, case
        participant = dl.read(participant_id)
        assert isinstance(participant, CaseParticipant)
        return participant, case

    @pytest.mark.spec("CM-14-012")
    @pytest.mark.spec("CM-14-005")
    def test_reporter_seeded_as_signatory(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """AC-1: reporter is a signatory after initialization."""

        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id=_CASE_ACTOR_URI,
        )
        _seed_report(dl)
        _run_full_bt(make_payload, dl)

        participant, case = self._get_reporter_participant(dl)
        assert participant is not None, "Reporter participant must exist"
        assert participant.is_signatory(case.active_embargo_id), (
            "Reporter must be seeded with an AGREED row for the active"
            f" embargo at case initialization (CM-14-005), got"
            f" {participant.embargo_consents!r}"
        )

    def test_reporter_has_agreed_row_for_active_embargo(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """AC-2: reporter holds an AGREED row for the active embargo."""
        from vultron.core.states.participant_embargo_consent import (
            EmbargoConsentState,
        )

        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id=_CASE_ACTOR_URI,
        )
        _seed_report(dl)
        _run_full_bt(make_payload, dl)

        participant, case = self._get_reporter_participant(dl)
        assert participant is not None, "Reporter participant must exist"
        assert case.active_embargo_id is not None
        assert (
            participant.consent_for(case.active_embargo_id)
            == EmbargoConsentState.AGREED
        ), (
            "Reporter must hold an AGREED row for the active embargo"
            " (CM-14-005 AC-2)"
        )

    def test_no_active_embargo_reporter_gets_no_consent_row(self) -> None:
        """AC-3: SeedReporterSignatoryNode no-ops gracefully when no active embargo."""
        from vultron.core.behaviors.case.nodes import (
            SeedReporterSignatoryNode,
        )
        from vultron.core.models.case import VulnerabilityCase
        from vultron.core.models.case_participant import CaseParticipant
        from vultron.core.models.report import VulnerabilityReport

        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id=_CASE_ACTOR_URI,
        )
        # Build a minimal case with no active embargo and a reporter participant
        case = make(
            VulnerabilityCase, attributed_to=CASE_OWNER_ID, id_=_CASE_URI
        )
        reporter_participant = make(
            CaseParticipant,
            id_="https://example.org/participants/reporter",
            attributed_to=_REPORTER_URI,
            context=_CASE_URI,
        )
        dl.save(reporter_participant)
        case.actor_participant_index[_REPORTER_URI] = reporter_participant.id_
        case.case_participants.append(reporter_participant.id_)
        dl.save(case)
        report = make(
            VulnerabilityReport, id_=_REPORT_URI, attributed_to=_REPORTER_URI
        )
        dl.save(report)

        node = SeedReporterSignatoryNode(report_id=_REPORT_URI)
        tree = py_trees.composites.Sequence(
            name="TestSeq", memory=False, children=[node]
        )
        client = py_trees.blackboard.Client(name="TestSetupAC3")
        client.register_key(key="case_id", access=py_trees.common.Access.WRITE)
        client.case_id = _CASE_URI

        from vultron.core.behaviors.bridge import BTBridge

        result = run_tree(
            BTBridge(
                datalayer=dl,
                sync_port=SyncActivityAdapter(dl),
            ),
            tree=tree,
            actor_id=_CASE_ACTOR_URI,
        )
        assert result.status == py_trees.common.Status.SUCCESS, (
            "SeedReporterSignatoryNode must return SUCCESS when no active"
            " embargo (AC-3, best-effort)"
        )
        stored_participant = dl.read(reporter_participant.id_)
        assert isinstance(stored_participant, CaseParticipant)
        assert stored_participant.embargo_consents == [], (
            "Reporter must get no consent row when no active embargo exists"
            " (CM-14-005 AC-3)"
        )

    @pytest.mark.spec("CLP-07-013")
    @pytest.mark.spec("CM-18-007")
    def test_reporter_creation_entry_carries_rows_not_status_consent(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """AC-4: the reporter's record carries its rows; its status, none.

        The reporter's ``add_case_participant_to_case`` entry carries the record
        as created (CLP-07-013): the stored record's consent rows
        (CM-18-007) and one ``ParticipantStatus`` with no ``emConsentState``
        or ``embargoAdherence`` key, consent being per-embargo (ADR-0122).
        """
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id=_CASE_ACTOR_URI,
        )
        _seed_report(dl)
        _run_full_bt(make_payload, dl)

        participant, case = self._get_reporter_participant(dl)
        assert participant is not None
        assert participant.embargo_consents, "the reporter holds a row"

        entry = _participant_creation_entry(dl, case.id_, _REPORTER_URI)
        _assert_entry_carries_rows_not_status_consent(entry, participant)

    def test_no_report_reporter_seeding_does_not_fail_sequence(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """Reporter seeding skips gracefully when report is absent."""
        from vultron.core.models.case import VulnerabilityCase

        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id=_CASE_ACTOR_URI,
        )
        # Deliberately NOT seeding the report
        _run_full_bt(make_payload, dl)

        cases = list(dl.list_objects("VulnerabilityCase"))
        assert cases, "Case must still be created even without a seeded report"
        case = cases[0]
        assert isinstance(case, VulnerabilityCase)
        # Owner participant must still be present
        assert _VENDOR_URI in case.actor_participant_index


class TestADR0041LedgerEntries:
    """ADR-0041 AC-4: canonical ledger entries committed natively."""

    @pytest.mark.spec("CLP-07-013")
    def test_commits_the_creation_sequence_the_trigger_commits(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """The proposal path's entries follow the one creation rule (#4440).

        ``creation_entry_sequence`` reads the sequence off the resulting case
        file: genesis, each embargo the register names, each report, then
        per seated record one
        ``add_case_participant_to_case`` followed by an entry per later status,
        then each case status (CLP-07-013).  The create-case trigger is
        pinned to the same rule in ``test_create.py``, so a case created
        either way commits the same entries.
        """
        from test.support.ledger import (
            creation_entry_sequence,
            ledger_entries,
        )

        dl = SqliteDataLayer("sqlite:///:memory:", actor_id=_CASE_ACTOR_URI)
        _seed_report(dl)
        _run_full_bt(make_payload, dl)
        (case,) = dl.list_objects("VulnerabilityCase")
        assert isinstance(case, VulnerabilityCase)

        expected = creation_entry_sequence(dl, case)
        entries = ledger_entries(dl, case.id_)

        assert [
            (e.semantic_type, e.log_object_id)
            for e in entries[: len(expected)]
        ] == expected

    @pytest.mark.spec("RF-08-005")
    @pytest.mark.spec("CM-24-023")
    def test_each_creation_record_names_the_create(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """The case's ``Create`` causes every opening record, so each names it,
        its immediate cause, not the proposal that caused the ``Create``
        (RF-08-005, ADR-0204); a report's ``Add`` names the report's Offer
        instead (CP-01-007)."""
        from test.support.ledger import ledger_entries
        from vultron.core.use_cases.received.case_proposal import (
            CreateCaseProposalReceivedUseCase,
        )

        dl = SqliteDataLayer("sqlite:///:memory:", actor_id=_CASE_ACTOR_URI)
        _seed_report(dl)
        event = _make_full_event(make_payload)
        run_in_act(
            CreateCaseProposalReceivedUseCase(
                dl,
                event,
                wire_render_port=As2WireRenderAdapter(),
                trigger_activity=TriggerActivityAdapter(dl),
                sync_port=SyncActivityAdapter(dl),
            )
        )
        (case,) = dl.list_objects("VulnerabilityCase")

        entries = ledger_entries(dl, case.id_)
        (genesis,) = [e for e in entries if e.semantic_type == "create_case"]
        named = {
            e.semantic_type: e.payload_snapshot.get("inReplyTo")
            for e in entries
            if e.semantic_type not in ("create_case", "add_report_to_case")
        }
        assert {
            "add_case_participant_to_case",
            "add_case_status_to_case",
        } <= set(named)
        assert set(named.values()) == {genesis.payload_snapshot["id"]}
        assert genesis.payload_snapshot["id"] != event.activity_id

    def test_create_case_ledger_entry_present(
        self, make_payload: Callable[..., Any]
    ) -> None:
        from vultron.core.models.case import VulnerabilityCase

        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id=_CASE_ACTOR_URI,
        )
        _seed_report(dl)
        _run_full_bt(make_payload, dl)

        cases = list(dl.list_objects("VulnerabilityCase"))
        assert cases
        case = cases[0]
        assert isinstance(case, VulnerabilityCase)
        case_id = case.id_

        entries = list(dl.list_objects("CaseLedgerEntry"))
        semantic_types = {getattr(e, "semantic_type", None) for e in entries}
        assert "create_case" in semantic_types, (
            "create_case ledger entry must be committed natively (AC-4)"
        )

        # All create_case entries must have actor = CaseActor
        create_entries = [
            e
            for e in entries
            if getattr(e, "semantic_type", None) == "create_case"
            and getattr(e, "context", None) == case_id
        ]
        assert create_entries, "create_case entry must reference the case_id"
        for entry in create_entries:
            snapshot = getattr(entry, "payload_snapshot", {})
            assert snapshot.get("actor") == _CASE_ACTOR_URI, (
                f"create_case actor must be CaseActor, got {snapshot.get('actor')}"
            )

    def test_add_report_to_case_entry_present(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """add_report_to_case ledger entry must be committed with actor=CaseActor (AC-4)."""
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id=_CASE_ACTOR_URI,
        )
        _seed_report(dl)
        _run_full_bt(make_payload, dl)

        cases = list(dl.list_objects("VulnerabilityCase"))
        assert cases
        case_id = cases[0].id_

        entries = list(dl.list_objects("CaseLedgerEntry"))
        report_entries = [
            e
            for e in entries
            if getattr(e, "semantic_type", None) == "add_report_to_case"
            and getattr(e, "context", None) == case_id
        ]
        assert report_entries, (
            "add_report_to_case ledger entry must be committed natively (AC-4)"
        )
        for entry in report_entries:
            snapshot = getattr(entry, "payload_snapshot", {})
            assert snapshot.get("actor") == _CASE_ACTOR_URI, (
                f"add_report_to_case actor must be CaseActor, got {snapshot.get('actor')}"
            )

    def test_add_participant_status_entries_present(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """The CASE_MANAGER's later RM statuses are status entries (CM-23-007)."""
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id=_CASE_ACTOR_URI,
        )
        _seed_report(dl)
        _run_full_bt(make_payload, dl)

        entries = list(dl.list_objects("CaseLedgerEntry"))
        semantic_types = [getattr(e, "semantic_type", None) for e in entries]
        assert "add_participant_status_to_participant" in semantic_types, (
            "add_participant_status_to_participant entries must be present (AC-4)"
        )

    @pytest.mark.spec("SIG-05-005")
    def test_add_case_status_is_signed_by_the_case_actor(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """The genesis add_case_status_to_case names its signer as actor.

        The CaseActor builds and signs the record, so it is the ``actor``;
        the vendor that set the genesis status is the status's
        ``attributed_to`` (SIG-05-004, SIG-05-005).
        """
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id=_CASE_ACTOR_URI,
        )
        _seed_report(dl)
        _run_full_bt(make_payload, dl)

        entries = list(dl.list_objects("CaseLedgerEntry"))
        cs_entries = [
            e
            for e in entries
            if getattr(e, "semantic_type", None) == "add_case_status_to_case"
        ]
        assert cs_entries, "add_case_status_to_case entry must be present"
        for entry in cs_entries:
            snapshot = getattr(entry, "payload_snapshot", {})
            assert snapshot.get("actor") == _CASE_ACTOR_URI
            assert snapshot["object"]["attributedTo"] == _VENDOR_URI


class TestCM18007InitLedgerEntries:
    """CM-18-007 and CM-14-003: one init entry per participant; vendor is seeded."""

    @pytest.mark.spec("CLP-07-013")
    @pytest.mark.spec("CM-23-007")
    def test_exactly_one_creation_entry_per_participant(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """Each seated record is created once; only the CaseActor moves on.

        One ``add_case_participant_to_case`` entry per record, in roster order
        (CM-18-007 AC-3, CLP-07-013), plus two status entries: the
        CaseActor's VALID and ACCEPTED, RECEIVED being the first status its
        record was created with (CM-23-007, ADR-0051).
        """
        from test.support.ledger import ledger_entries
        from vultron.core.models.case import VulnerabilityCase

        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id=_CASE_ACTOR_URI,
        )
        _seed_report(dl)
        _run_full_bt(make_payload, dl)

        cases = list(dl.list_objects("VulnerabilityCase"))
        assert cases
        case = cases[0]
        assert isinstance(case, VulnerabilityCase)

        entries = ledger_entries(dl, case.id_)
        created = [
            e.log_object_id
            for e in entries
            if e.semantic_type == _CREATE_PARTICIPANT
        ]
        assert created == [str(_as_id(p)) for p in case.case_participants], (
            "one add_case_participant_to_case entry per record, in roster order"
            " (CM-18-007, CLP-07-013)"
        )
        status_entries = [e for e in entries if e.semantic_type == _ADD_STATUS]
        assert len(status_entries) == 2, (
            f"only the CaseActor's VALID and ACCEPTED follow its creation"
            f" (CM-23-007), got {len(status_entries)}"
        )

    @pytest.mark.spec("CLP-07-013")
    @pytest.mark.spec("CM-18-007")
    def test_vendor_case_owner_creation_entry_carries_its_rows(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """The vendor (CASE_OWNER) record is created in the ledger with its
        signatory row (CM-14-003, CM-18-007), and no status it carries has a
        consent key: consent is per-embargo on the record (ADR-0122)."""
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id=_CASE_ACTOR_URI,
        )
        _seed_report(dl)
        _run_full_bt(make_payload, dl)

        (case,) = dl.list_objects("VulnerabilityCase")
        assert isinstance(case, VulnerabilityCase)
        vendor = dl.read(case.actor_participant_index[_VENDOR_URI])
        assert isinstance(vendor, CaseParticipant)
        assert vendor.is_signatory(case.active_embargo_id), "CM-14-003"

        entry = _participant_creation_entry(dl, case.id_, _VENDOR_URI)
        _assert_entry_carries_rows_not_status_consent(entry, vendor)


@pytest.mark.spec("CP-09-004")
class TestADR0041InlineParticipantsPayload:
    """ADR-0041 AC-5: Create(VulnerabilityCase) embeds inline participant objects."""

    def test_create_payload_has_inline_participants(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """The queued Create must embed participants as objects, not IDs."""
        from vultron.core.use_cases.received.case_proposal import (
            CreateCaseProposalReceivedUseCase,
        )

        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id=_CASE_ACTOR_URI,
        )
        _seed_report(dl)
        event = _make_full_event(make_payload)

        run_in_act(
            CreateCaseProposalReceivedUseCase(
                dl,
                event,
                wire_render_port=As2WireRenderAdapter(),
                trigger_activity=TriggerActivityAdapter(dl),
                sync_port=SyncActivityAdapter(dl),
            )
        )

        payload = _queued_create(dl)

        obj_field = payload.get("object") or payload.get("object_")
        assert isinstance(obj_field, dict), (
            "Create(VulnerabilityCase) payload.object must be an inline dict,"
            f" not {type(obj_field).__name__!r}"
        )
        participants = obj_field.get("caseParticipants", [])
        assert participants, (
            "Inline case object must have at least one participant (AC-5)"
        )
        # Each participant must be a dict (inline object), not a bare ID string.
        for p in participants:
            assert isinstance(p, dict), (
                f"caseParticipants entries must be inline dicts, got {type(p).__name__!r}"
            )

    def test_vendor_participant_inline_in_payload(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """Vendor participant must appear as inline object in Create payload."""
        from vultron.core.use_cases.received.case_proposal import (
            CreateCaseProposalReceivedUseCase,
        )

        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id=_CASE_ACTOR_URI,
        )
        _seed_report(dl)
        event = _make_full_event(make_payload)

        run_in_act(
            CreateCaseProposalReceivedUseCase(
                dl,
                event,
                wire_render_port=As2WireRenderAdapter(),
                trigger_activity=TriggerActivityAdapter(dl),
                sync_port=SyncActivityAdapter(dl),
            )
        )

        payload = _queued_create(dl)
        obj_field = payload.get("object") or payload.get("object_")
        assert isinstance(obj_field, dict)

        participants = obj_field.get("caseParticipants", [])
        attributed_tos = {
            p.get("attributedTo") or p.get("attributed_to")
            for p in participants
            if isinstance(p, dict)
        }
        assert _VENDOR_URI in attributed_tos, (
            f"Vendor '{_VENDOR_URI}' must appear as inline participant in"
            " Create(VulnerabilityCase) payload (AC-5)"
        )


@pytest.mark.spec("CP-05-006")
class TestADR0041Idempotency:
    """ADR-0041 / CP-05-006: re-processing a proposal is idempotent.

    The ADR explicitly warns that a prior attempt shifted ledger indices and
    broke replication timing.  A duplicate ``Create(CaseProposal)`` (after
    the first delivery committed) must reuse the existing case and must NOT
    create duplicate participants or duplicate ledger entries.
    """

    def test_duplicate_proposal_no_duplicate_participants_or_entries(
        self, make_payload: Callable[..., Any]
    ) -> None:
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id=_CASE_ACTOR_URI,
        )
        _seed_report(dl)

        # First delivery — creates the case, participants and ledger entries.
        _run_full_bt(make_payload, dl)

        from vultron.core.models.case import VulnerabilityCase

        cases = list(dl.list_objects("VulnerabilityCase"))
        assert len(cases) == 1
        case = cases[0]
        assert isinstance(case, VulnerabilityCase)
        case_id = case.id_
        first_index = dict(case.actor_participant_index)
        entries_before = [
            e
            for e in dl.list_objects("CaseLedgerEntry")
            if getattr(e, "context", None) == case_id
        ]

        # Second delivery of the SAME proposal — LoadExistingCaseNode must
        # reuse the case.
        _run_full_bt(make_payload, dl)

        cases_after = list(dl.list_objects("VulnerabilityCase"))
        assert len(cases_after) == 1, (
            "duplicate proposal must not create a second case"
        )
        reused = cases_after[0]
        assert isinstance(reused, VulnerabilityCase)
        assert reused.id_ == case_id

        assert dict(reused.actor_participant_index) == first_index, (
            "duplicate proposal must not add duplicate participants"
            " (participant index must be unchanged)"
        )

        entries_after = [
            e
            for e in dl.list_objects("CaseLedgerEntry")
            if getattr(e, "context", None) == case_id
        ]
        assert len(entries_after) == len(entries_before), (
            "duplicate proposal must not append duplicate ledger entries"
            f" (before={len(entries_before)}, after={len(entries_after)}) —"
            " ledger-index stability is required (ADR-0041)"
        )

    def test_idempotent_even_when_the_clock_moves_between_deliveries(
        self, make_payload: Callable[..., Any], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The same guarantee, with the timing coincidence removed.

        The test above does not pin the clock.  ``as_Base`` stamps
        ``published``/``updated`` with ``now_utc`` at construction, so
        rebuilding a snapshot on a later clock read restamps every object it
        embeds — and a dedup
        comparing snapshots byte-for-byte then misses and appends duplicate
        indices.  That made this class's guarantee a coin flip: green locally,
        red on slower CI, which is how it was found.

        Advancing the clock on every read forces the worst case rather than
        sleeping for it, so a regression fails here every time instead of
        occasionally somewhere else.
        """
        from datetime import datetime, timedelta, timezone

        from vultron.core.models._helpers import clock as helpers_clock

        class _AdvancingClock:
            """A ``datetime`` stand-in whose ``now()`` steps forward a second.

            Patched into ``_helpers.clock`` rather than onto the models: the
            ``published``/``updated`` defaults capture ``now_utc`` itself at
            class-definition time, so patching that name has no effect once the
            fields are built.  ``now_utc`` looks ``datetime`` up in its own
            module at call time, which does.
            """

            def __init__(self, start: datetime) -> None:
                self._t = start

            def now(self, tz: timezone | None = None) -> datetime:
                self._t += timedelta(seconds=1)
                return self._t

        monkeypatch.setattr(
            helpers_clock,
            "datetime",
            _AdvancingClock(datetime.now(UTC)),
        )

        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id=_CASE_ACTOR_URI,
        )
        _seed_report(dl)
        _run_full_bt(make_payload, dl)

        case_id = next(iter(dl.list_objects("VulnerabilityCase"))).id_
        entries_before = [
            e
            for e in dl.list_objects("CaseLedgerEntry")
            if getattr(e, "context", None) == case_id
        ]
        assert entries_before, "first delivery must have written the ledger"

        _run_full_bt(make_payload, dl)

        entries_after = [
            e
            for e in dl.list_objects("CaseLedgerEntry")
            if getattr(e, "context", None) == case_id
        ]
        assert len(entries_after) == len(entries_before), (
            "a retry is the same assertion no matter how much later it"
            " arrives; restamped published/updated values must not defeat the"
            f" ledger dedup (before={len(entries_before)},"
            f" after={len(entries_after)}) — ADR-0041"
        )


def _announced_case_creates(dl: SqliteDataLayer) -> list[str]:
    """Ids of the ``Create(VulnerabilityCase)`` activities queued to *dl*'s
    outbox, one per queueing."""
    return [
        activity_id
        for activity_id in dl.outbox_list()
        if getattr(dl.read(activity_id), "type_", None) == "Create"
    ]


def _queued_accepts(dl: SqliteDataLayer) -> list[str]:
    """Ids of the ``Accept`` activities queued to *dl*'s outbox."""
    return [
        activity_id
        for activity_id in dl.outbox_list()
        if getattr(dl.read(activity_id), "type_", None) == "Accept"
    ]


class TestARedeliveryAnnouncesTheCaseOnce:
    """A redelivered proposal announces its case once (CP-05-005, #4146).

    The Create's id is derived from the proposal, and a redelivery that finds
    that activity stored queues nothing new.
    """

    @pytest.mark.spec("CP-05-005")
    @pytest.mark.spec("CP-05-006")
    def test_a_redelivery_after_a_late_failure_announces_the_case_once(
        self, make_payload: Callable[..., Any], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from py_trees.common import Status

        from vultron.core.behaviors.case.nodes import (
            CommitNativeLedgerEntriesNode,
        )

        dl = SqliteDataLayer("sqlite:///:memory:", actor_id=_CASE_ACTOR_URI)
        _seed_report(dl)
        with monkeypatch.context() as patch:
            # The leaf after EmitCreateVulnerabilityCaseNode fails, so the whole
            # creation rolls back, its queued Create with it (ADR-0146).
            patch.setattr(
                CommitNativeLedgerEntriesNode,
                "update",
                lambda self: Status.FAILURE,
            )
            _run_full_bt(make_payload, dl)
        assert _announced_case_creates(dl) == []

        _run_full_bt(make_payload, dl)

        assert len(_announced_case_creates(dl)) == 1
        assert dl.list_objects("CaseLedgerEntry"), (
            "the redelivery commits the creation the first one rolled back"
        )

    @pytest.mark.spec("CP-05-006")
    def test_a_redelivered_proposal_queues_no_second_create(
        self, make_payload: Callable[..., Any]
    ) -> None:
        dl = SqliteDataLayer("sqlite:///:memory:", actor_id=_CASE_ACTOR_URI)
        _seed_report(dl)
        _run_full_bt(make_payload, dl)
        (first,) = _announced_case_creates(dl)

        result = _run_full_bt(make_payload, dl)

        assert result.disposition == HandlerDisposition.APPLIED
        assert _announced_case_creates(dl) == [first]

    @pytest.mark.spec("ID-04-004")
    @pytest.mark.spec("CP-05-006")
    @pytest.mark.spec("CP-05-012")
    def test_a_redelivered_proposal_resends_the_same_accept(
        self, make_payload: Callable[..., Any]
    ) -> None:
        dl = SqliteDataLayer("sqlite:///:memory:", actor_id=_CASE_ACTOR_URI)
        _seed_report(dl)
        _run_full_bt(make_payload, dl)
        (first,) = _queued_accepts(dl)

        # Still queued: the redelivery adds nothing to the queue.
        _run_full_bt(make_payload, dl)
        assert _queued_accepts(dl) == [first]

        # Delivered: the redelivery re-queues the same Accept, not a new one.
        while dl.outbox_pop() is not None:
            pass
        _run_full_bt(make_payload, dl)
        assert _queued_accepts(dl) == [first]


class TestADR0041GenesisCommitFailure:
    """The genesis create_case commit failure must not be masked."""

    @staticmethod
    def _case_with_no_entries(
        make_payload: Callable[..., Any],
        dl: SqliteDataLayer,
        monkeypatch: pytest.MonkeyPatch,
    ) -> VulnerabilityCase:
        """Run the tree with the creation commit skipped; return the case.

        Every record is written and nothing is committed, so the commit node
        can then be run alone against a real, uncommitted case.
        """
        from py_trees.common import Status

        from vultron.core.behaviors.case.nodes import (
            CommitNativeLedgerEntriesNode,
        )

        with monkeypatch.context() as patch:
            patch.setattr(
                CommitNativeLedgerEntriesNode,
                "update",
                lambda self: Status.SUCCESS,
            )
            _run_full_bt(make_payload, dl)
        (case,) = dl.list_objects("VulnerabilityCase")
        assert isinstance(case, VulnerabilityCase)
        assert dl.list_objects("CaseLedgerEntry") == []
        return case

    @staticmethod
    def _run_commit_node(
        dl: SqliteDataLayer, case_id: str, **context: Any
    ) -> BTExecutionResult:
        """Run the creation commit node alone, in a tree, on *case_id*."""
        from vultron.core.behaviors.case.nodes import (
            CommitNativeLedgerEntriesNode,
        )

        return run_tree(
            BTBridge(
                datalayer=dl, trigger_activity=TriggerActivityAdapter(dl)
            ),
            tree=CommitNativeLedgerEntriesNode(report_id=_REPORT_URI),
            actor_id=_CASE_ACTOR_URI,
            case_id=case_id,
            sync_port=SyncActivityAdapter(dl),
            **context,
        )

    @pytest.mark.spec("SL-03-003")
    def test_genesis_create_case_failure_aborts(
        self,
        make_payload: Callable[..., Any],
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """A failed genesis create_case commit returns FAILURE (not SUCCESS).

        The genesis entry is the root of the CaseActor's hash chain; a
        best-effort SUCCESS would hide that the canonical ledger has no root.
        In the tree the FAILURE rolls the whole creation back (ADR-0146).
        """
        from py_trees.common import Status

        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id=_CASE_ACTOR_URI,
        )
        _seed_report(dl)
        case = self._case_with_no_entries(make_payload, dl, monkeypatch)
        attempted = fail_commits(monkeypatch)
        caplog.set_level(logging.DEBUG)

        result = self._run_commit_node(
            dl, case.id_, create_case_activity_id=_CREATE_ID
        )

        assert result.status == Status.FAILURE, (
            "genesis create_case commit failure must propagate as FAILURE,"
            " not be masked as best-effort SUCCESS"
        )
        assert result.internal_error is False
        assert "genesis create_case ledger commit failed" in (
            result.feedback_message or ""
        )
        assert attempted == [case.id_], "nothing is tried after genesis"
        assert dl.list_objects("CaseLedgerEntry") == []
        # The reason is one DEBUG fact; the runner logs the refusal (SL-03-003).
        own = [
            r
            for r in caplog.records
            if "genesis create_case ledger commit failed" in r.message
            and r.name.endswith(
                "proposal_ledger.CommitNativeLedgerEntriesNode"
            )
        ]
        assert own, "the node records its reason"
        assert {r.levelno for r in own} == {logging.DEBUG}, own

    @pytest.mark.spec("CLP-07-011")
    @pytest.mark.parametrize(
        ("create_id", "reason"),
        [
            pytest.param(
                None,
                "no Create(VulnerabilityCase) was built",
                id="no-create-built",
            ),
            pytest.param(
                f"{_CREATE_ID}-never-sealed",
                "is not sealed",
                id="create-not-sealed",
            ),
        ],
    )
    def test_a_genesis_with_no_sealed_create_fails(
        self,
        make_payload: Callable[..., Any],
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
        create_id: str | None,
        reason: str,
    ) -> None:
        """No genesis entry is committed from a Create that is not there.

        The genesis entry is the built ``Create(VulnerabilityCase)`` itself
        (CLP-07-011), so a creation that built none, or whose id names no
        sealed body, fails with its cause and commits nothing.
        """
        from py_trees.common import Status

        dl = SqliteDataLayer("sqlite:///:memory:", actor_id=_CASE_ACTOR_URI)
        _seed_report(dl)
        case = self._case_with_no_entries(make_payload, dl, monkeypatch)
        context = (
            {} if create_id is None else {"create_case_activity_id": create_id}
        )

        caplog.set_level(logging.DEBUG)

        result = self._run_commit_node(dl, case.id_, **context)

        assert result.status == Status.FAILURE
        assert result.internal_error is False
        message = result.feedback_message or ""
        assert "genesis create_case ledger commit failed" in message
        assert reason in message
        assert dl.list_objects("CaseLedgerEntry") == []
        # Our own records' fault, never hidden at DEBUG (SL-03-001).
        own = [
            r
            for r in caplog.records
            if "genesis create_case ledger commit failed" in r.message
            and r.name.endswith(
                "proposal_ledger.CommitNativeLedgerEntriesNode"
            )
        ]
        assert own
        assert {r.levelno for r in own} == {logging.WARNING}, own

    @pytest.mark.spec("CLP-07-013")
    def test_a_failed_later_entry_fails_and_stops_the_sequence(
        self, make_payload: Callable[..., Any], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """After genesis every entry is required too (#4442).

        The first entry that fails to commit stops the sequence, so no later
        entry is committed out of order, the handler does not report the
        creation as applied, and the creation is rolled back.
        """
        from vultron.adapters.driven.sync_activity_adapter import (
            SyncActivityAdapter,
        )
        from vultron.core.use_cases.received.case_proposal import (
            CreateCaseProposalReceivedUseCase,
        )

        dl = SqliteDataLayer("sqlite:///:memory:", actor_id=_CASE_ACTOR_URI)
        _seed_report(dl)
        attempted = fail_commits(monkeypatch, allowed=1)

        result = run_in_act(
            CreateCaseProposalReceivedUseCase(
                dl,
                _make_full_event(make_payload),
                wire_render_port=As2WireRenderAdapter(),
                trigger_activity=TriggerActivityAdapter(dl),
                sync_port=SyncActivityAdapter(dl),
            )
        )

        assert result.disposition is not HandlerDisposition.APPLIED
        assert "creation entries stop there" in (result.reason or "")
        assert len(attempted) == 2, "nothing is tried after the failed entry"
        _assert_nothing_of_the_case_is_left(dl)

    @pytest.mark.spec("CLP-07-013")
    @pytest.mark.spec("CP-09-009")
    @pytest.mark.spec("CM-14-007")
    def test_each_creation_entry_that_fails_leaves_nothing_of_the_case(
        self, make_payload: Callable[..., Any], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """AC-1, AC-3: no record of the case outlives a failed entry (#4442).

        Each creation entry in turn is made to fail, genesis first.  The
        whole creation rolls back with it (ADR-0146): the case, its
        participant records and statuses, its case status, the embargo, the
        queued ``Accept`` and ``Create`` and every entry
        committed before the failed one.
        """
        from test.support.ledger import creation_entry_sequence

        reference = SqliteDataLayer(
            "sqlite:///:memory:", actor_id=_CASE_ACTOR_URI
        )
        _seed_report(reference)
        _run_full_bt(make_payload, reference)
        (case,) = reference.list_objects("VulnerabilityCase")
        assert isinstance(case, VulnerabilityCase)
        sequence = creation_entry_sequence(reference, case)
        assert len(sequence) > 4, sequence
        # In-memory stores for one actor share a database: start each run
        # from an empty one.
        reference.clear_all()

        for allowed, (semantic_type, _object_id) in enumerate(sequence):
            dl = SqliteDataLayer(
                "sqlite:///:memory:", actor_id=_CASE_ACTOR_URI
            )
            _seed_report(dl)
            with monkeypatch.context() as patch:
                fail_commits(patch, allowed=allowed)
                result = _run_full_bt(make_payload, dl)
            assert result.disposition is not HandlerDisposition.APPLIED, (
                semantic_type
            )
            assert semantic_type in (result.reason or ""), result.reason
            _assert_nothing_of_the_case_is_left(dl)
            dl.clear_all()

    @pytest.mark.spec("CLP-07-013")
    @pytest.mark.spec("CP-05-008")
    def test_a_redelivery_after_a_failed_later_entry_creates_the_case(
        self, make_payload: Callable[..., Any], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A rolled-back creation leaves nothing to finish: redelivery redoes it.

        The ledger then holds the sequence an uninterrupted creation commits.
        """
        from test.support.ledger import (
            creation_entry_sequence,
            ledger_entries,
        )

        dl = SqliteDataLayer("sqlite:///:memory:", actor_id=_CASE_ACTOR_URI)
        _seed_report(dl)
        with monkeypatch.context() as patch:
            fail_commits(patch, allowed=1)
            first = _run_full_bt(make_payload, dl)
        assert first.disposition is not HandlerDisposition.APPLIED
        _assert_nothing_of_the_case_is_left(dl)

        result = _run_full_bt(make_payload, dl)

        assert result.disposition == HandlerDisposition.APPLIED
        (case,) = dl.list_objects("VulnerabilityCase")
        assert isinstance(case, VulnerabilityCase)
        expected = creation_entry_sequence(dl, case)
        assert len(expected) > 1, expected
        entries = ledger_entries(dl, case.id_)
        assert [
            (e.semantic_type, e.log_object_id)
            for e in entries[: len(expected)]
        ] == expected

    @pytest.mark.spec("CLP-07-013")
    @pytest.mark.spec("SL-03-001")
    def test_a_seated_record_missing_from_the_store_stops_the_sequence(
        self,
        make_payload: Callable[..., Any],
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """A record the case seats but the store lacks has no entry to carry it.

        No replica could learn of it, so the creation entries stop there and
        the node fails, rather than skipping the record (CLP-07-013).  The
        node builds every entry before the first commits, so the missing
        record is found before any commit is tried.
        """
        from py_trees.common import Status

        dl = SqliteDataLayer("sqlite:///:memory:", actor_id=_CASE_ACTOR_URI)
        _seed_report(dl)
        case = self._case_with_no_entries(make_payload, dl, monkeypatch)
        missing = str(_as_id(case.case_participants[0]))
        dl.delete("CaseParticipant", missing)
        # Counts every commit and lets each through.
        attempted = fail_commits(monkeypatch, allowed=10**6)
        caplog.set_level(logging.DEBUG)

        result = self._run_commit_node(
            dl, case.id_, create_case_activity_id=_CREATE_ID
        )

        message = result.feedback_message or ""
        assert result.status == Status.FAILURE
        assert result.internal_error is False
        assert missing in message
        assert "creation entries stop there" in message
        assert attempted == [], "no entry is committed out of order"
        assert dl.list_objects("CaseLedgerEntry") == []
        # Our own store's fault, never hidden at DEBUG (SL-03-001).
        own = [
            r
            for r in caplog.records
            if missing in r.message
            and r.name.endswith(
                "proposal_ledger.CommitNativeLedgerEntriesNode"
            )
        ]
        assert own
        assert {r.levelno for r in own} == {logging.WARNING}, own

    def test_a_refusal_the_loop_names_no_entry_for_is_a_wiring_fault(
        self,
    ) -> None:
        """The refusal names the refused entry; with none, it is our fault.

        Defensive: the commit loop always stops at an entry this node
        published, so only a direct call reaches the branch.
        """
        from vultron.core.behaviors.case.nodes import (
            CommitNativeLedgerEntriesNode,
        )
        from vultron.errors import VultronWiringError

        node = CommitNativeLedgerEntriesNode(report_id=_REPORT_URI)

        with pytest.raises(VultronWiringError, match="stopped at no entry"):
            node._on_commit_refused("refused")

    def test_case_not_found_is_best_effort_success(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """case-not-found in the ledger node is best-effort SUCCESS."""
        from py_trees.common import Status

        from vultron.core.behaviors.case.nodes import (
            CommitNativeLedgerEntriesNode,
        )

        node = CommitNativeLedgerEntriesNode(report_id=_REPORT_URI)
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id=_CASE_ACTOR_URI,
        )
        node.datalayer = dl
        node.actor_id = _CASE_ACTOR_URI
        node._case_id_bb = "urn:uuid:does-not-exist"

        assert node.update() == Status.SUCCESS, (
            "case-not-found must be best-effort SUCCESS (the ledger is an"
            " audit record, not a precondition for the outbound emissions)"
        )


# ---------------------------------------------------------------------------
# CM-23-005/006/007 — CaseActor RM lifecycle bootstrap (ADR-0051)
# ---------------------------------------------------------------------------


class TestCaseActorRMLifecycleBootstrap:
    """CM-23-005/007: CaseActor emits 3 bootstrap ParticipantStatus records."""

    @pytest.mark.spec("CM-02-014")
    def test_bootstrap_statuses_created_on_case_init(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """Three bootstrap ParticipantStatus records exist after initialization.

        CM-23-005: CaseActor MUST track its own RM lifecycle via a
        CaseParticipant record with RM.RECEIVED, RM.VALID, and RM.ACCEPTED
        ParticipantStatus entries during case initialization.
        """
        from vultron.core.models.case import VulnerabilityCase
        from vultron.core.models.case_participant import CaseParticipant
        from vultron.core.models.participant_status import ParticipantStatus
        from vultron.core.states.rm import RM
        from vultron.enums.roles import CVDRole

        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id=_CASE_ACTOR_URI,
        )
        _seed_report(dl)
        _run_full_bt(make_payload, dl)

        cases = list(dl.list_objects("VulnerabilityCase"))
        assert cases, "A VulnerabilityCase must be created"
        case = cases[0]
        assert isinstance(case, VulnerabilityCase)

        # Locate the CaseActor participant
        participant_id = case.actor_participant_index.get(_CASE_ACTOR_URI)
        assert participant_id is not None, (
            "CaseActor must be in actor_participant_index"
        )
        participant = dl.read(participant_id)
        assert isinstance(participant, CaseParticipant)
        assert CVDRole.CASE_MANAGER in participant.roles

        # Extract inline or persisted ParticipantStatus records
        statuses = []
        for ps_ref in participant.participant_statuses:
            if isinstance(ps_ref, ParticipantStatus):
                statuses.append(ps_ref)
            elif isinstance(ps_ref, str):
                ps = dl.read(ps_ref)
                if isinstance(ps, ParticipantStatus):
                    statuses.append(ps)

        rm_states = [ps.rm.state for ps in statuses if ps.rm is not None]
        assert RM.RECEIVED in rm_states, (
            "Bootstrap must include RM.RECEIVED (CM-23-005, CM-23-006)"
        )
        assert RM.VALID in rm_states, (
            "Bootstrap must include RM.VALID (CM-23-005, CM-23-006)"
        )
        assert RM.ACCEPTED in rm_states, (
            "Bootstrap must include RM.ACCEPTED (CM-23-005, CM-23-006)"
        )

    @pytest.mark.spec("CM-23-007")
    @pytest.mark.spec("CLP-07-013")
    def test_bootstrap_statuses_produce_ledger_entries(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """Three RM transitions are represented in the canonical ledger.

        CM-23-007: the CaseActor's RM.RECEIVED, RM.VALID and RM.ACCEPTED are
        each in its ledger.  Its record is created carrying RECEIVED, its
        first status, in its ``add_case_participant_to_case`` entry; VALID then
        ACCEPTED follow as ``add_participant_status_to_participant`` entries
        (CLP-07-013).
        """
        from test.support.ledger import ledger_entries
        from vultron.core.states.rm import RM

        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id=_CASE_ACTOR_URI,
        )
        _seed_report(dl)
        _run_full_bt(make_payload, dl)
        (case,) = dl.list_objects("VulnerabilityCase")

        creation = _participant_creation_entry(dl, case.id_, _CASE_ACTOR_URI)
        created_with = [
            RM(status["rmState"])
            for status in creation.payload_snapshot["object"][
                "participantStatuses"
            ]
        ]
        assert created_with == [RM.RECEIVED], (
            "the CaseActor's record is created with RM.RECEIVED (CM-23-007)"
        )

        later = [
            RM(e.payload_snapshot["object"]["rmState"])
            for e in ledger_entries(dl, case.id_)
            if e.semantic_type == _ADD_STATUS
            and e.payload_snapshot["object"].get("attributedTo")
            == _CASE_ACTOR_URI
        ]
        assert later == [RM.VALID, RM.ACCEPTED], (
            "the CaseActor's RM.VALID then RM.ACCEPTED are status entries"
            " (CM-23-007)"
        )

    def test_bootstrap_statuses_idempotent_on_duplicate(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """Duplicate proposal does not add extra CaseActor statuses.

        The idempotency guard in AddCaseActorParticipantNode returns SUCCESS
        immediately when the CaseActor is already in actor_participant_index,
        so a second CreateCaseProposalReceivedUseCase run must not grow the
        participant's status list.
        """
        from vultron.core.models.case import VulnerabilityCase
        from vultron.core.models.case_participant import CaseParticipant
        from vultron.core.models.participant_status import ParticipantStatus

        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id=_CASE_ACTOR_URI,
        )
        _seed_report(dl)
        _run_full_bt(make_payload, dl)

        # Run a second time — duplicate delivery
        _run_full_bt(make_payload, dl)

        cases = list(dl.list_objects("VulnerabilityCase"))
        assert cases
        case = cases[0]
        assert isinstance(case, VulnerabilityCase)

        participant_id = case.actor_participant_index.get(_CASE_ACTOR_URI)
        assert participant_id is not None
        participant = dl.read(participant_id)
        assert isinstance(participant, CaseParticipant)

        statuses = [
            ps
            for ps_ref in participant.participant_statuses
            for ps in [
                (
                    ps_ref
                    if isinstance(ps_ref, ParticipantStatus)
                    else dl.read(ps_ref)
                )
            ]
            if isinstance(ps, ParticipantStatus)
            and getattr(ps, "attributed_to", None) == _CASE_ACTOR_URI
        ]
        assert len(statuses) == 3, (
            f"Expected exactly 3 bootstrap statuses for CaseActor, got"
            f" {len(statuses)} — duplicate delivery must not add extras"
        )


# ---------------------------------------------------------------------------
# AllParticipantsRMClosedConditionNode — Case Actor participates in check
# ---------------------------------------------------------------------------


class TestAllParticipantsRMClosedIncludesCaseActor:
    """ADR-0051: CASE_MANAGER skip removed; CaseActor RM.CLOSED is required."""

    def _make_case_with_participants(
        self, dl: SqliteDataLayer
    ) -> VulnerabilityCase:
        """Seed a case with vendor (CASE_OWNER) and case-actor (CASE_MANAGER)."""
        from vultron.core.models.case import VulnerabilityCase
        from vultron.core.models.case_participant import CaseParticipant
        from vultron.core.models.dimensions import RmDimension
        from vultron.core.models.participant_status import ParticipantStatus
        from vultron.core.states.rm import RM
        from vultron.enums.roles import CVDRole

        def _mk_ps(actor_uri: str, rm_state: RM) -> ParticipantStatus:
            ps = make(
                ParticipantStatus,
                context=_CASE_URI,
                rm=RmDimension(state=rm_state),
                attributed_to=actor_uri,
                cvd_role=[CVDRole.CASE_OWNER],
            )
            dl.save(ps)
            return ps

        vendor_ps = _mk_ps(_VENDOR_URI, RM.CLOSED)
        vendor_participant = make(
            CaseParticipant,
            attributed_to=_VENDOR_URI,
            context=_CASE_URI,
            case_roles=[CVDRole.CASE_OWNER],
            participant_statuses=[vendor_ps],
        )
        dl.save(vendor_participant)

        case_actor_ps_list = [
            _mk_ps(_CASE_ACTOR_URI, RM.RECEIVED),
            _mk_ps(_CASE_ACTOR_URI, RM.VALID),
            _mk_ps(_CASE_ACTOR_URI, RM.ACCEPTED),
        ]
        case_actor_participant = make(
            CaseParticipant,
            attributed_to=_CASE_ACTOR_URI,
            context=_CASE_URI,
            case_roles=[CVDRole.COORDINATOR, CVDRole.CASE_MANAGER],
            participant_statuses=case_actor_ps_list,
        )
        dl.save(case_actor_participant)

        case = make(
            VulnerabilityCase, id_=_CASE_URI, attributed_to=_VENDOR_URI
        )
        case.add_participant(vendor_participant)
        case.add_participant(case_actor_participant)
        dl.save(case)
        return case

    def test_returns_failure_when_case_actor_not_closed(self) -> None:
        """FAILURE when CaseActor is at RM.ACCEPTED, not RM.CLOSED.

        ADR-0051: the CASE_MANAGER skip was removed so that the CaseActor's
        RM.CLOSED participates in the all-closed check.
        """
        from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
        from vultron.core.behaviors.status.nodes.conditions import (
            AllParticipantsRMClosedConditionNode,
        )

        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id=_CASE_ACTOR_URI,
        )
        self._make_case_with_participants(dl)
        # CaseActor is at RM.ACCEPTED (not RM.CLOSED) — should block.

        node = AllParticipantsRMClosedConditionNode(case_id=_CASE_URI)
        node.datalayer = dl

        from py_trees.common import Status

        result = node.update()
        assert result == Status.FAILURE, (
            "AllParticipantsRMClosed must return FAILURE when CaseActor is"
            " not yet at RM.CLOSED (ADR-0051 — CASE_MANAGER skip removed)"
        )

    def test_returns_success_when_all_including_case_actor_closed(
        self,
    ) -> None:
        """SUCCESS when every participant (including CaseActor) is RM.CLOSED."""
        from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
        from vultron.core.behaviors.status.nodes.conditions import (
            AllParticipantsRMClosedConditionNode,
        )
        from vultron.core.models.case_participant import CaseParticipant
        from vultron.core.models.dimensions import RmDimension
        from vultron.core.models.participant_status import ParticipantStatus
        from vultron.core.states.rm import RM
        from vultron.enums.roles import CVDRole

        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id=_CASE_ACTOR_URI,
        )
        case = self._make_case_with_participants(dl)

        # Advance CaseActor to RM.CLOSED
        participant_id = case.actor_participant_index.get(_CASE_ACTOR_URI)
        assert participant_id is not None
        participant = dl.read(participant_id)
        assert isinstance(participant, CaseParticipant)

        closed_ps = make(
            ParticipantStatus,
            context=_CASE_URI,
            rm=RmDimension(state=RM.CLOSED),
            attributed_to=_CASE_ACTOR_URI,
            cvd_role=[CVDRole.COORDINATOR, CVDRole.CASE_MANAGER],
        )
        dl.save(closed_ps)
        participant.participant_statuses.append(closed_ps)
        dl.save(participant)

        node = AllParticipantsRMClosedConditionNode(case_id=_CASE_URI)
        node.datalayer = dl

        from py_trees.common import Status

        result = node.update()
        assert result == Status.SUCCESS, (
            "AllParticipantsRMClosed must return SUCCESS when all participants"
            " including the CaseActor are at RM.CLOSED (ADR-0051)"
        )


# ---------------------------------------------------------------------------
# Per-actor isolation: the case-actor's records land in the case-actor's store
# and are invisible from any other actor's (CM-01-001, ADR-0073).
#
# These tests used to compare the injected DataLayer against the process-global
# singleton for the *same* actor.  ADR-0073 makes those the same store by
# construction — store identity is the configured URL plus the actor — so that
# comparison can no longer fail and would assert nothing.  The invariant worth
# guarding is the one #2238 was filed about: another actor must not be able to
# see these writes.  A leak now shows up as records appearing in the vendor's
# store, which is a real defect rather than a naming accident.
# ---------------------------------------------------------------------------


class TestCreateCaseProposalReceivedBTCaseActorRecords:
    """Records land in the case-actor's store and nowhere else (CM-01-001).

    ``CreateCaseProposalReceivedUseCase`` runs as the case actor, so all its
    writes (VulnerabilityCase, CaseParticipant, CaseLedgerEntry, …) belong in
    the case actor's store.  The vendor's store — a different actor, and the
    other participant in this exchange — must show none of them.
    """

    @pytest.fixture
    def vendor_dl(self) -> Iterator[SqliteDataLayer]:
        """The vendor's own store — must stay empty of the case actor's writes."""
        dl = SqliteDataLayer("sqlite:///:memory:", actor_id=_VENDOR_URI)
        yield dl
        dl.close()

    def _run(
        self, make_payload: MakePayload, case_actor_dl: SqliteDataLayer
    ) -> None:
        """Run the full BT against *case_actor_dl*; seed report there too."""
        _seed_report(case_actor_dl)
        _run_full_bt(make_payload, case_actor_dl)

    def test_vulnerability_case_not_visible_to_vendor(
        self, make_payload: Callable[..., Any], vendor_dl: SqliteDataLayer
    ) -> None:
        """VulnerabilityCase is written to the case actor's store only (AC-1)."""
        case_actor_dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id=_CASE_ACTOR_URI,
        )
        self._run(make_payload, case_actor_dl)

        cases_on_injected = list(
            case_actor_dl.list_objects("VulnerabilityCase")
        )
        cases_on_vendor = list(vendor_dl.list_objects("VulnerabilityCase"))

        assert cases_on_injected, (
            "VulnerabilityCase must be created on the injected DataLayer (AC-1)"
        )
        assert not cases_on_vendor, (
            "VulnerabilityCase must NOT appear in the vendor's store"
            " (CM-01-001)"
        )

    def test_case_participants_not_visible_to_vendor(
        self, make_payload: Callable[..., Any], vendor_dl: SqliteDataLayer
    ) -> None:
        """CaseParticipant records land in the case actor's store only."""
        case_actor_dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id=_CASE_ACTOR_URI,
        )
        self._run(make_payload, case_actor_dl)

        participants_on_injected = list(
            case_actor_dl.list_objects("CaseParticipant")
        )
        participants_on_vendor = list(
            vendor_dl.list_objects("CaseParticipant")
        )

        assert participants_on_injected, (
            "CaseParticipant records must be created on the injected DataLayer"
        )
        assert not participants_on_vendor, (
            "CaseParticipant records must NOT appear in the vendor's store"
        )

    def test_ledger_entries_not_visible_to_vendor(
        self, make_payload: Callable[..., Any], vendor_dl: SqliteDataLayer
    ) -> None:
        """CaseLedgerEntry records land in the case actor's store only."""
        case_actor_dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id=_CASE_ACTOR_URI,
        )
        self._run(make_payload, case_actor_dl)

        entries_on_injected = list(
            case_actor_dl.list_objects("CaseLedgerEntry")
        )
        entries_on_vendor = list(vendor_dl.list_objects("CaseLedgerEntry"))

        assert entries_on_injected, (
            "CaseLedgerEntry records must be created on the injected DataLayer"
            " (ADR-0041)"
        )
        assert not entries_on_vendor, (
            "CaseLedgerEntry records must NOT appear in the vendor's store"
        )

    def test_vendor_participant_index_lives_in_the_case_actor_store(
        self, make_payload: Callable[..., Any], vendor_dl: SqliteDataLayer
    ) -> None:
        """The vendor is indexed on the case in the *case actor's* store.

        The sharpest guard of the four: a node that wrote the case to some other
        actor's store would leave the case actor without the index entry that
        every later participant lookup depends on.
        """
        from vultron.core.models.case import VulnerabilityCase

        case_actor_dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id=_CASE_ACTOR_URI,
        )
        self._run(make_payload, case_actor_dl)

        cases_on_injected = list(
            case_actor_dl.list_objects("VulnerabilityCase")
        )
        assert cases_on_injected, (
            "VulnerabilityCase must exist on case_actor_dl"
        )
        case = cases_on_injected[0]
        assert isinstance(case, VulnerabilityCase)
        assert _VENDOR_URI in case.actor_participant_index, (
            "Vendor must be in actor_participant_index on the injected DL"
        )

        assert not list(vendor_dl.list_objects("VulnerabilityCase")), (
            "VulnerabilityCase must not appear in the vendor's store — the case"
            " actor creates the case in its own store only (CM-01-001)"
        )


# ---------------------------------------------------------------------------
# #2482: the stored report keeps its reporter
# ---------------------------------------------------------------------------

_REPORTER_URI_2482 = "https://example.org/actors/finder-2482"
_REPORT_URI_2482 = "urn:uuid:report-2482-0000-0000-000000000001"


def _proposal_with_inline_report() -> as_CaseProposal:
    """A proposal carrying its report inline, as CP-01-004 requires."""
    from vultron.wire.as2.vocab.objects.vulnerability_report import (
        as_VulnerabilityReport,
    )

    report = make(
        as_VulnerabilityReport,
        id_=_REPORT_URI_2482,
        name="ISSUE-2482",
        content="the vulnerability the proposal is about",
        attributed_to=_REPORTER_URI_2482,
    )
    return make(
        as_CaseProposal,
        id_=_PROPOSAL_URI,
        attributed_to=_VENDOR_URI,
        object_=report,
        target=_CASE_ACTOR_URI,
    )


def test_store_proposal_report_keeps_the_reporter(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """#2482: the report is stored *with* its ``attributed_to``.

    The reporter is the whole point of storing the report: three downstream
    nodes derive the reporter participant, its ledger entry and the embargo
    signatory seed from ``report.attributed_to``. Each skips "best-effort" when
    it is missing, so losing it costs the reporter a case replica and raises
    nothing.

    It was lost to a spelling mismatch. The tree received the proposal as a
    ``by_alias=True`` wire dump — needed because the ``Accept`` must carry the
    proposal inline (CP-05-003, CP-05-009) — in which the reporter is spelled
    ``attributedTo``. Rebuilding the report by validating that dict against the
    *core* model, which declares ``attributed_to`` and sets
    ``extra="ignore"``, dropped the key silently and reported "has no
    attributed_to" from three nodes away.
    """
    from vultron.core.behaviors.case.nodes import (
        StoreProposalReportNode,
    )
    from vultron.core.models.report import VulnerabilityReport

    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=_CASE_ACTOR_URI)
    proposal = _proposal_with_inline_report()

    node = StoreProposalReportNode(
        report_id=_REPORT_URI_2482,
        # by_alias=True is what the real use case passes.
        proposal_dict=proposal.model_dump(
            mode="json", by_alias=True, serialize_as_any=True
        ),
        inline_report=cast(Any, proposal.object_),
    )
    py_trees.blackboard.Blackboard.storage.clear()
    result = run_tree(
        BTBridge(
            datalayer=dl,
            sync_port=SyncActivityAdapter(dl),
        ),
        tree=node,
        actor_id=_CASE_ACTOR_URI,
    )
    assert result.status == py_trees.common.Status.SUCCESS

    stored = dl.read(_REPORT_URI_2482)
    assert isinstance(stored, VulnerabilityReport), (
        f"the report must be stored; got {type(stored).__name__}"
    )
    assert stored.attributed_to == _REPORTER_URI_2482, (
        "the reporter must survive into the store — it is who becomes a"
        f" participant; got {stored.attributed_to!r}"
    )
    assert stored.content == "the vulnerability the proposal is about"


def test_store_proposal_report_falls_back_to_the_wire_dict(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Without a pre-converted report the node still stores what it can.

    Paths that do not come through the received-side use case (replay, CLI)
    have only the proposal dict. That fallback must keep working, so the
    reporter-preserving path is an addition rather than a replacement.
    """
    from vultron.core.behaviors.case.nodes import (
        StoreProposalReportNode,
    )
    from vultron.core.models.report import VulnerabilityReport

    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=_CASE_ACTOR_URI)
    proposal = _proposal_with_inline_report()

    node = StoreProposalReportNode(
        report_id=_REPORT_URI_2482,
        # Core spelling, as a non-wire caller would already have.
        proposal_dict=proposal.model_dump(mode="json", serialize_as_any=True),
    )
    py_trees.blackboard.Blackboard.storage.clear()
    result = run_tree(
        BTBridge(
            datalayer=dl,
            sync_port=SyncActivityAdapter(dl),
        ),
        tree=node,
        actor_id=_CASE_ACTOR_URI,
    )
    assert result.status == py_trees.common.Status.SUCCESS
    assert isinstance(dl.read(_REPORT_URI_2482), VulnerabilityReport)


# ---------------------------------------------------------------------------
# CM-02-001 / CM-02-019 — one CaseActor per case; two actors keep distinct IDs
# ---------------------------------------------------------------------------


@pytest.mark.spec("CM-02-001")
@pytest.mark.spec("CM-02-019")
@pytest.mark.spec("CBT-01-003")
class TestCaseActorIsOneParticipantDistinctFromTheOwner:
    """The proposal flow's snapshot names exactly one CaseActor, and it is not the owner.

    CM-02-010 lets one actor hold both roles; when the proposal flow yields two
    actors, each keeps its own actor ID (CM-02-019), and that is what is asserted here.

    Under ADR-0041 "CaseActor" is the participant holding
    ``CVDRole.CASE_MANAGER``, not a per-case ``Service`` object — the earlier
    reading is what produced the phantom per-case identity (#1872), and the
    tests that covered these two requirements went with the node that minted it.
    Both requirements survive the rewording and are asserted here against the
    snapshot the CaseActor actually builds.

    Co-location is what makes CM-02-019 worth asserting: this store belongs to
    the CaseActor and the vendor is a participant in it, so nothing about the
    layout would stop the two from collapsing into one identity. Under ADR-0073
    that collapse would also merge two stores that must stay separate.
    """

    def _bootstrap_case(
        self, make_payload: Callable[..., Any]
    ) -> VulnerabilityCase:
        from vultron.core.models.case import VulnerabilityCase

        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id=_CASE_ACTOR_URI,
        )
        _seed_report(dl)
        _run_full_bt(make_payload, dl)

        cases = [
            c
            for c in dl.list_objects("VulnerabilityCase")
            if isinstance(c, VulnerabilityCase)
        ]
        assert len(cases) == 1, "the proposal bootstraps exactly one case"
        self._dl = dl
        return cases[0]

    def _managers(self, case: VulnerabilityCase) -> list[str]:
        """Return the actor ids of the participants holding CASE_MANAGER."""
        from vultron.core.models.case_participant import CaseParticipant
        from vultron.enums.roles import CVDRole

        managers = []
        for actor_id, participant_id in case.actor_participant_index.items():
            participant = self._dl.read(participant_id)
            if not isinstance(participant, CaseParticipant):
                continue
            if CVDRole.CASE_MANAGER in participant.roles:
                managers.append(actor_id)
        return managers

    @pytest.mark.spec("PCR-01-002")
    @pytest.mark.spec("CBT-01-014")
    def test_exactly_one_participant_holds_case_manager(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """CM-02-001, read as the role rather than as a ``Service`` record.

        Two managers would mean two actors each entitled to write the canonical
        ledger, which is the authority CM-02-002 makes exclusive.
        """
        case = self._bootstrap_case(make_payload)
        assert self._managers(case) == [_CASE_ACTOR_URI]

    @pytest.mark.spec("CBT-01-015")
    def test_the_case_manager_also_holds_coordinator(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """The participant holding CASE_MANAGER also carries COORDINATOR."""
        from vultron.core.models.case_participant import CaseParticipant
        from vultron.enums.roles import CVDRole

        case = self._bootstrap_case(make_payload)
        manager = self._dl.read(case.actor_participant_index[_CASE_ACTOR_URI])
        assert isinstance(manager, CaseParticipant)
        assert CVDRole.CASE_MANAGER in manager.roles
        assert CVDRole.COORDINATOR in manager.roles

    @pytest.mark.spec("CBT-01-016")
    def test_the_case_manager_is_not_the_case_owner(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """CM-02-019: when two actors enact the roles, their IDs are distinct.

        If these ever coincided, the CaseActor's replication to the owner would
        become a message an actor sends itself — delivery discards those, so the
        owner would silently never receive its own case.
        """
        from vultron.core.models.case_participant import CaseParticipant
        from vultron.enums.roles import CVDRole

        case = self._bootstrap_case(make_payload)
        owner_participant_id = case.actor_participant_index.get(_VENDOR_URI)
        assert owner_participant_id is not None, (
            "the proposer is a participant"
        )
        owner = self._dl.read(owner_participant_id)
        assert isinstance(owner, CaseParticipant)
        assert CVDRole.CASE_OWNER in owner.roles

        assert _VENDOR_URI not in self._managers(case)
        assert CVDRole.CASE_MANAGER not in owner.roles


# ---------------------------------------------------------------------------
# EP-04-003 / EP-04-004: the Reporter's proposed terms at case creation
# ---------------------------------------------------------------------------


class TestEP04SenderProposalAtCaseCreation:
    """The Reporter's proposed embargo reaches creation and is compared.

    The proposal arrives on the Offer the CaseProposal carries inline
    (CP-01-008).  Shortest-wins runs between it and the case owner's actor
    default (EP-04-003); the protocol default is never a candidate
    (EP-04-006); the winning sender event keeps its identity with its
    ``context`` rewritten to the case (EP-04-017); the loser becomes a pending
    revision (EP-04-016).  #3392.
    """

    _SENDER_END_DAYS = 10
    _ACTOR_DEFAULT = timedelta(days=30)

    @pytest.fixture(autouse=True)
    def _inside_an_act(self) -> Iterator[None]:
        """The inbox handles each delivery inside an act (ADR-0176), and the
        Reporter's terms are measured from its instant."""
        from vultron.core.behaviors.bridge.act_instant import (
            act_instant_in_tree_run,
        )
        from vultron.core.models._helpers import now_utc

        with act_instant_in_tree_run(now_utc()):
            yield

    #: The policy the proposing vendor's inline profile carries, if any.
    _owner_policy: timedelta | None = None

    def _event_with_terms(
        self,
        make_payload: MakePayload,
        *,
        sender_days: int,
        terms_context: str = _REPORT_URI,
        proposal_id: str = _PROPOSAL_URI,
        terms: EmbargoEvent | None = None,
    ) -> tuple[Any, EmbargoEvent]:
        from datetime import datetime

        from vultron.core.models.embargo_event import EmbargoEvent
        from vultron.wire.as2.factories import rm_submit_report_activity
        from vultron.wire.as2.vocab.base.objects.activities.transitive import (
            as_Create,
        )
        from vultron.wire.as2.vocab.objects.vulnerability_report import (
            as_VulnerabilityReport,
        )

        report = make(
            as_VulnerabilityReport,
            id_=_REPORT_URI,
            attributed_to=_REPORTER_URI,
            content="x",
        )
        if terms is None:
            terms = make(
                EmbargoEvent,
                id_=f"{_REPORT_URI}/embargo_proposals/1",
                context=terms_context,
                end_time=datetime.now(tz=UTC) + timedelta(days=sender_days),
            )
        if terms_context == _REPORT_URI:
            offer = rm_submit_report_activity(
                report,
                to=_VENDOR_URI,
                actor=_REPORTER_URI,
                proposed_embargo=terms,
                at=authored_at(),
            )
        else:
            # The factory refuses terms about another subject on the sending
            # side (EP-04-009); a non-conforming sender is simulated past it.
            offer = rm_submit_report_activity(
                report, to=_VENDOR_URI, actor=_REPORTER_URI, at=authored_at()
            ).model_copy(update={"proposed_embargo": terms})
        proposal = make(
            as_CaseProposal,
            id_=proposal_id,
            attributed_to=_VENDOR_URI,
            object_=report,
            target=_CASE_ACTOR_URI,
            in_reply_to=offer,
        )
        activity = make(
            as_Create,
            actor=_vendor_profile(self._owner_policy),
            object_=proposal,
            to=[_CASE_ACTOR_URI],
        )
        event = make_payload(activity)
        return (
            event.model_copy(update={"receiving_actor_id": _CASE_ACTOR_URI}),
            terms,
        )

    def _publish_owner_policy(self) -> None:
        """Give the CASE_OWNER an actor default — the proposing vendor's.

        The case is attributed to the proposing actor (CP-09-001), so it is
        that actor's policy that competes under shortest-wins (EP-04-003),
        never one the CaseActor published.  It travels on the vendor's inline
        profile, the Create's ``actor`` (CP-01-010).
        """
        self._owner_policy = self._ACTOR_DEFAULT

    def _execute(
        self,
        make_payload: MakePayload,
        dl: SqliteDataLayer,
        *,
        sender_days: int,
        **terms_kwargs: Any,
    ) -> EmbargoEvent:
        """Deliver the proposal with the sender's terms; return the terms."""
        from vultron.core.use_cases.received.case_proposal import (
            CreateCaseProposalReceivedUseCase,
        )

        event, terms = self._event_with_terms(
            make_payload, sender_days=sender_days, **terms_kwargs
        )
        run_in_act(
            CreateCaseProposalReceivedUseCase(
                dl,
                event,
                wire_render_port=As2WireRenderAdapter(),
                trigger_activity=TriggerActivityAdapter(dl),
                sync_port=SyncActivityAdapter(dl),
            )
        )
        return terms

    def _run(
        self,
        make_payload: MakePayload,
        dl: SqliteDataLayer,
        *,
        sender_days: int,
        **terms_kwargs: Any,
    ) -> tuple[VulnerabilityCase, EmbargoEvent]:
        terms = self._execute(
            make_payload, dl, sender_days=sender_days, **terms_kwargs
        )
        (case,) = [
            c
            for c in dl.list_objects("VulnerabilityCase")
            if isinstance(c, VulnerabilityCase)
        ]
        return case, terms

    @staticmethod
    def _store() -> SqliteDataLayer:
        dl = SqliteDataLayer("sqlite:///:memory:", actor_id=_CASE_ACTOR_URI)
        _seed_report(dl)
        return dl

    @pytest.mark.spec("CP-01-021")
    @pytest.mark.spec("EP-04-004")
    @pytest.mark.spec("EP-04-007")
    @pytest.mark.spec("EP-04-017")
    def test_a_lone_sender_proposal_becomes_the_active_embargo_about_the_case(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """No actor default: the sender's terms win outright, at their stated
        length (shorter than nothing competes with, EP-04-007), and the event
        the Reporter sent is the case's embargo with its context rewritten."""
        from vultron.core.models.embargo_event import EmbargoEvent

        dl = self._store()
        case, terms = self._run(
            make_payload, dl, sender_days=self._SENDER_END_DAYS
        )

        assert case.current_status.em.state == EM.ACTIVE
        assert case.active_embargo_id == terms.id_
        embargo = dl.read(terms.id_)
        assert isinstance(embargo, EmbargoEvent)
        assert embargo.context == case.id_
        assert embargo.end_time == terms.end_time
        assert case.proposed_embargo_ids == []

    @pytest.mark.spec("VP-05-003")
    def test_the_senders_terms_begin_when_the_case_accepts_them(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """The Reporter wrote its terms a day before the case accepted them.

        The embargo in force begins at the creation act that accepted them,
        not when the Reporter wrote them (#6985).  The stored record keeps
        the Reporter's terms and starts with its register entry.
        """
        from vultron.core.behaviors.bridge.act_instant import (
            inherited_act_instant,
        )
        from vultron.core.models.embargo_event import EmbargoEvent

        dl = self._store()
        # The class runs each delivery inside one act (``_inside_an_act``).
        created_at = inherited_act_instant()
        assert created_at is not None
        written_at = created_at - timedelta(days=1)
        terms = make(
            EmbargoEvent,
            id_=f"{_REPORT_URI}/embargo_proposals/1",
            context=_REPORT_URI,
            published=written_at,
            updated=written_at,
            start_time=written_at,
            end_time=created_at + timedelta(days=self._SENDER_END_DAYS),
        )

        case, _ = self._run(
            make_payload,
            dl,
            sender_days=self._SENDER_END_DAYS,
            terms=terms,
        )

        active = case.active_embargo
        assert active is not None
        assert active.id_ == terms.id_
        assert active.start_time == created_at
        held = dl.read(terms.id_)
        assert isinstance(held, EmbargoEvent)
        assert held.start_time == created_at
        assert held.end_time == terms.end_time

    @pytest.mark.spec("EP-04-003")
    @pytest.mark.spec("EP-04-016")
    @pytest.mark.spec("VP-07-005")
    def test_shorter_sender_proposal_wins_and_the_actor_default_is_a_revision(
        self, make_payload: Callable[..., Any]
    ) -> None:
        from vultron.core.models.embargo_event import EmbargoEvent

        dl = self._store()
        self._publish_owner_policy()
        case, terms = self._run(
            make_payload, dl, sender_days=self._SENDER_END_DAYS
        )

        assert case.active_embargo_id == terms.id_
        assert case.current_status.em.state == EM.REVISE
        (revision_id,) = case.proposed_embargo_ids
        revision = dl.read(revision_id)
        assert isinstance(revision, EmbargoEvent)
        assert revision.context == case.id_
        assert revision.end_time > terms.end_time
        assert revision.end_time - terms.end_time > timedelta(days=19)

    @pytest.mark.spec("EP-04-003")
    @pytest.mark.spec("CP-09-001")
    def test_the_case_actors_own_policy_is_not_the_actor_default(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """The CASE_MANAGER creates the case but its policy never competes.

        A five-day CaseActor policy would beat the sender's ten days; the
        owner's thirty-day default must not, so the sender's terms win.
        """
        from vultron.core.models.actor import VultronService
        from vultron.core.models.embargo_policy import EmbargoPolicy

        dl = self._store()
        self._publish_owner_policy()
        dl.save(
            make(
                VultronService,
                id_=_CASE_ACTOR_URI,
                embargo_policy=make(
                    EmbargoPolicy,
                    attributed_to=_CASE_ACTOR_URI,
                    preferred_duration=timedelta(days=5),
                ),
            )
        )
        case, terms = self._run(
            make_payload, dl, sender_days=self._SENDER_END_DAYS
        )

        assert case.attributed_to == _VENDOR_URI
        assert case.active_embargo_id == terms.id_

    @pytest.mark.spec("EP-04-003")
    @pytest.mark.spec("EP-04-004")
    @pytest.mark.spec("EP-04-016")
    @pytest.mark.spec("VP-07-004")
    def test_shorter_actor_default_wins_and_the_sender_proposal_is_a_revision(
        self, make_payload: Callable[..., Any]
    ) -> None:
        from vultron.core.models.embargo_event import EmbargoEvent

        dl = self._store()
        self._publish_owner_policy()
        case, terms = self._run(make_payload, dl, sender_days=60)

        assert case.active_embargo_id != terms.id_
        active = dl.read(case.active_embargo_id or "")
        assert isinstance(active, EmbargoEvent)
        assert active.end_time < terms.end_time
        assert case.current_status.em.state == EM.REVISE
        # The Reporter's own event is the pending revision, now about the case.
        assert case.proposed_embargo_ids == [terms.id_]
        revision = dl.read(terms.id_)
        assert isinstance(revision, EmbargoEvent)
        assert revision.context == case.id_
        assert revision.end_time == terms.end_time

    # -- EP-04-011: the creation-time revision is relayed like any other ----

    @staticmethod
    def _invites(dl: SqliteDataLayer) -> list[Any]:
        """Every ``Invite`` the CaseActor queued, in outbox order."""
        return [
            activity
            for activity in (dl.read(i) for i in dl.outbox_list())
            if getattr(activity, "type_", None) == "Invite"
        ]

    def _assert_relayed(
        self,
        dl: SqliteDataLayer,
        case: VulnerabilityCase,
        *,
        loser: str,
        winner: str,
    ) -> None:
        from vultron.core.models._helpers import _as_id
        from vultron.core.sync_helpers import recorded_entries_for_case

        (revision_id,) = case.proposed_embargo_ids
        proposal_id = case.pending_embargo_proposal_index[revision_id]
        (invite,) = self._invites(dl)
        assert invite.id_ == proposal_id
        assert [_as_id(r) for r in invite.to] == [winner]
        assert _as_id(invite.actor) == _CASE_ACTOR_URI
        assert _as_id(invite.attributed_to) == loser
        assert _as_id(invite.object_) == revision_id
        assert proposal_id in {
            entry.log_object_id
            for entry in recorded_entries_for_case(case_id=case.id_, dl=dl)
        }
        # A signatory asked about a revision gets an INVITED row for the
        # revision and keeps its AGREED row for the active terms
        # (EP-09-004, ADR-0122).
        from vultron.core.models.case_participant import CaseParticipant
        from vultron.core.states.participant_embargo_consent import (
            EmbargoConsentState,
        )

        stored = dl.read(case.id_)
        assert isinstance(stored, VulnerabilityCase)
        invitee = dl.read(stored.actor_participant_index[winner])
        assert isinstance(invitee, CaseParticipant)
        assert invitee.is_signatory(stored.active_embargo_id)
        assert invitee.consent_for(revision_id) == EmbargoConsentState.INVITED
        # Proposing the revision is the loser's consent to it (MSM-07-022):
        # the executing CaseActor and the winner record nothing (#4152).
        proposer = dl.read(stored.actor_participant_index[loser])
        assert isinstance(proposer, CaseParticipant)
        assert proposer.consent_for(revision_id) == EmbargoConsentState.AGREED
        case_actor_record = stored.actor_participant_index.get(_CASE_ACTOR_URI)
        assert case_actor_record is not None, "the CaseActor is a participant"
        executor = dl.read(case_actor_record)
        assert isinstance(executor, CaseParticipant)
        assert executor.consent_for(revision_id) is (
            EmbargoConsentState.UNINVITED
        )
        # The invitee holds the case before an Invite about it (CP-09-003,
        # CM-14-011): the relay is queued after Create(VulnerabilityCase).
        labels = _outbox_labels(dl)
        assert labels.index("Create(VulnerabilityCase)") < labels.index(
            "Invite(EmbargoEvent)"
        )
        # The Create carries the case whole, rendered before the relay: it
        # must not carry the Invite's index entry, or the invitee's
        # idempotency guard reads the Invite as already answered and skips it.
        # The body the invitee is sent is the sealed one (OX-07-001); the
        # stored activity names the case by id, which reads back as it is now.
        body = read_sealed_body_dict(dl, str(_created_case_activity(dl).id_))
        assert body is not None, "the queued Create must have a sealed body"
        created = body["object"]
        assert created["type"] == "VulnerabilityCase"
        assert revision_id not in created.get(
            "pendingEmbargoProposalIndex", {}
        )

    @pytest.mark.spec("EP-04-011")
    @pytest.mark.spec("CM-24-001")
    @pytest.mark.spec("CM-24-002")
    @pytest.mark.spec("CM-14-014")
    @pytest.mark.spec("EP-04-024")
    @pytest.mark.spec("EP-04-025")
    @pytest.mark.spec("EP-04-026")
    @pytest.mark.spec("EP-04-027")
    def test_the_owners_losing_default_is_relayed_to_the_reporter(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """The Reporter's shorter terms won: the CASE_MANAGER relays the
        owner's longer default to the Reporter on the owner's behalf, under
        the id derived from the case proposal (OX-06-002), commits it, and
        only then indexes it
        (EP-04-025, EP-04-026, EP-08-002)."""
        dl = self._store()
        self._publish_owner_policy()
        case, _ = self._run(
            make_payload, dl, sender_days=self._SENDER_END_DAYS
        )

        self._assert_relayed(dl, case, loser=_VENDOR_URI, winner=_REPORTER_URI)

    @pytest.mark.spec("EP-04-011")
    @pytest.mark.spec("CM-24-001")
    @pytest.mark.spec("CM-24-002")
    @pytest.mark.spec("EP-04-024")
    @pytest.mark.spec("EP-04-025")
    @pytest.mark.spec("EP-04-026")
    @pytest.mark.spec("EP-04-027")
    def test_the_reporters_losing_terms_are_relayed_to_the_owner(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """The owner's shorter default won: the Reporter's longer terms go to
        the owner, attributed to the Reporter; the Reporter is not invited
        to its own proposal (EP-09-002)."""
        dl = self._store()
        self._publish_owner_policy()
        case, _ = self._run(make_payload, dl, sender_days=60)

        self._assert_relayed(dl, case, loser=_REPORTER_URI, winner=_VENDOR_URI)

    @pytest.mark.spec("EP-04-011")
    def test_a_tie_relays_nothing(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """Equal terms leave nothing contested, so there is nothing to relay.

        The sender's remaining time is measured from the act's instant, so
        the act is pinned to make it exactly the owner's thirty days.
        """
        from vultron.core.behaviors.bridge.act_instant import (
            act_instant_in_tree_run,
        )
        from vultron.core.models.embargo_event import EmbargoEvent

        now = datetime.now(tz=UTC).replace(microsecond=0)
        terms = make(
            EmbargoEvent,
            id_=f"{_REPORT_URI}/embargo_proposals/1",
            context=_REPORT_URI,
            end_time=now + self._ACTOR_DEFAULT,
        )
        dl = self._store()
        self._publish_owner_policy()
        with act_instant_in_tree_run(now):
            case, _ = self._run(make_payload, dl, sender_days=30, terms=terms)

        assert case.current_status.em.state == EM.ACTIVE
        assert case.proposed_embargo_ids == []
        assert case.pending_embargo_proposal_index == {}
        assert self._invites(dl) == []

    @pytest.mark.spec("EP-04-011")
    def test_a_failed_relay_is_an_internal_error_not_a_refusal(
        self, make_payload: Callable[..., Any], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """By the relay the proposal is accepted and the case initialized, so
        a revision the manager cannot relay is its own fault: the handler
        raises rather than refusing the sender (ADR-0095).  The relay is part
        of the creation act (CLP-07-015, ADR-0146), so nothing the act wrote
        is kept: no case, participant, embargo, ledger entry or queued
        activity."""
        from vultron.core.behaviors.case.nodes import (
            embargo_revision_relay as relay_module,
        )
        from vultron.errors import VultronBTInternalError

        monkeypatch.setattr(
            relay_module, "invitation_recipients", lambda *a, **k: []
        )
        dl = self._store()
        self._publish_owner_policy()

        with pytest.raises(
            VultronBTInternalError, match="is not an invitation recipient"
        ):
            self._run(make_payload, dl, sender_days=self._SENDER_END_DAYS)

        _assert_nothing_of_the_case_is_left(dl)

    @pytest.mark.spec("EP-04-011")
    @pytest.mark.spec("EP-08-002")
    @pytest.mark.spec("CLP-07-015")
    @pytest.mark.spec("IE-10-001")
    def test_a_redelivery_after_a_failed_relay_processes_the_proposal_fresh(
        self, make_payload: Callable[..., Any], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The failed relay rolled the whole creation back, so the inbox's
        redelivery — the copy intake archived (IE-10-001) — creates the case,
        registers the revision and relays it in one act, exactly once."""
        from test.core.use_cases.received._archived_redelivery import (
            archived_redelivery,
        )
        from vultron.core.use_cases.received.case_proposal import (
            CreateCaseProposalReceivedUseCase,
        )

        dl = self._store()
        self._publish_owner_policy()
        event, _ = self._event_with_terms(
            make_payload, sender_days=self._SENDER_END_DAYS
        )

        def _execute(
            delivered: CreateCaseProposalReceivedEvent,
        ) -> HandlerResult:
            return run_in_act(
                CreateCaseProposalReceivedUseCase(
                    dl,
                    delivered,
                    wire_render_port=As2WireRenderAdapter(),
                    trigger_activity=TriggerActivityAdapter(dl),
                    sync_port=SyncActivityAdapter(dl),
                )
            )

        monkeypatch.setattr(
            embargo_revision_relay, "invitation_recipients", lambda *a, **k: []
        )
        with pytest.raises(VultronBTInternalError):
            _execute(event)
        monkeypatch.undo()
        _assert_nothing_of_the_case_is_left(dl)

        redelivery = archived_redelivery(
            dl,
            event.activity_id,
            receiving_actor_id=event.receiving_actor_id,
        )
        assert isinstance(redelivery, CreateCaseProposalReceivedEvent)
        result = _execute(redelivery)

        assert result.disposition is HandlerDisposition.APPLIED, result.reason
        (case,) = [
            c
            for c in dl.list_objects("VulnerabilityCase")
            if isinstance(c, VulnerabilityCase)
        ]
        self._assert_relayed(dl, case, loser=_VENDOR_URI, winner=_REPORTER_URI)

        again = archived_redelivery(
            dl,
            event.activity_id,
            receiving_actor_id=event.receiving_actor_id,
        )
        assert isinstance(again, CreateCaseProposalReceivedEvent)
        _execute(again)
        assert len(self._invites(dl)) == 1

    @pytest.mark.spec("EP-04-011")
    @pytest.mark.spec("EP-04-012")
    def test_a_redelivered_proposal_relays_no_second_invite(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """Initialization runs once per case (EP-04-012), so a redelivered
        proposal registers no revision and relays no second Invite."""
        dl = self._store()
        self._publish_owner_policy()
        case, terms = self._run(
            make_payload, dl, sender_days=self._SENDER_END_DAYS
        )
        (first,) = self._invites(dl)

        again, _ = self._run(
            make_payload,
            dl,
            sender_days=self._SENDER_END_DAYS,
            proposal_id="https://example.org/proposals/p-002",
            terms=terms,
        )

        assert [i.id_ for i in self._invites(dl)] == [first.id_]
        assert (
            again.pending_embargo_proposal_index
            == case.pending_embargo_proposal_index
        )

    @pytest.mark.spec("EP-04-003")
    @pytest.mark.spec("CP-05-006")
    @pytest.mark.spec("EP-04-016")
    @pytest.mark.spec("EP-04-029")
    def test_a_second_proposal_for_the_same_report_registers_no_second_revision(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """The same Offer re-delivered makes the vendor propose again under a
        new proposal id; the CaseActor reuses the case and must leave its
        creation-time embargo alone — one active, one pending, no orphan.
        The report-with-embargo demo found two revisions here (#3393)."""
        from vultron.core.models.embargo_event import EmbargoEvent

        dl = self._store()
        self._publish_owner_policy()
        case, terms = self._run(
            make_payload, dl, sender_days=self._SENDER_END_DAYS
        )
        events_after_first = {e.id_ for e in dl.list_objects("EmbargoEvent")}
        assert case.current_status.em.state == EM.REVISE
        assert len(case.proposed_embargo_ids) == 1

        again, _ = self._run(
            make_payload,
            dl,
            sender_days=self._SENDER_END_DAYS,
            proposal_id="https://example.org/proposals/p-002",
            terms=terms,
        )

        assert again.id_ == case.id_
        assert again.current_status.em.state == EM.REVISE
        assert again.active_embargo_id == terms.id_
        assert again.proposed_embargo_ids == case.proposed_embargo_ids
        assert {
            e.id_ for e in dl.list_objects("EmbargoEvent")
        } == events_after_first
        revision = dl.read(again.proposed_embargo_ids[0])
        assert isinstance(revision, EmbargoEvent)

    @pytest.mark.spec("EP-04-012")
    @pytest.mark.spec("CP-05-006")
    def test_a_redelivery_after_the_embargo_exited_initializes_nothing(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """The same proposal redelivered after the case's embargo has ended
        reuses the case and is answered, and the terms it carries are not
        reconciled against the case: EM stays ``EXITED``, no embargo is
        attached and no ``EmbargoEvent`` is stored (EP-04-028, EP-04-029, #3986).

        Before the guard read the EM state, termination's cleared reference
        let the creation arm run: an orphan event, then the EM machine's
        refusal of ``EXITED → PROPOSED`` failed the tree before the Accept.
        """
        from vultron.core.use_cases.received.case_proposal import (
            CreateCaseProposalReceivedUseCase,
        )

        dl = self._store()
        case, terms = self._run(
            make_payload, dl, sender_days=self._SENDER_END_DAYS
        )
        assert case.current_status.em.state == EM.ACTIVE
        terminate(case, EmbargoTermination.other())
        dl.save(case)
        while dl.outbox_pop() is not None:
            pass
        events_before = {e.id_ for e in dl.list_objects("EmbargoEvent")}

        event, _ = self._event_with_terms(
            make_payload, sender_days=self._SENDER_END_DAYS, terms=terms
        )
        result = run_in_act(
            CreateCaseProposalReceivedUseCase(
                dl,
                event,
                wire_render_port=As2WireRenderAdapter(),
                trigger_activity=TriggerActivityAdapter(dl),
                sync_port=SyncActivityAdapter(dl),
            )
        )

        assert result.disposition == HandlerDisposition.APPLIED, result
        assert "Accept(CaseProposal)" in _outbox_labels(dl)
        (again,) = [
            c
            for c in dl.list_objects("VulnerabilityCase")
            if isinstance(c, VulnerabilityCase)
        ]
        assert again.id_ == case.id_
        assert again.current_status.em.state == EM.EXITED
        assert again.active_embargo_id is None
        assert again.proposed_embargo_ids == []
        assert {
            e.id_ for e in dl.list_objects("EmbargoEvent")
        } == events_before

    @pytest.mark.spec("EP-04-002")
    @pytest.mark.spec("EP-04-012")
    @pytest.mark.spec("CP-05-006")
    def test_a_redelivery_after_a_failed_activation_creates_the_case(
        self, make_payload: Callable[..., Any], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """AC-2 of #4123 through the whole received tree.

        The first delivery fails between PROPOSE and ACTIVATE.  The creation
        is one act (ADR-0146), so it leaves no case at all.  Redelivering the
        same ``Create(CaseProposal)`` creates the case afresh, and it ends
        ``EM.ACTIVE`` with the sender's embargo attached (EP-04-002).
        """
        from vultron.core.services.embargo_lifecycle import EmbargoLifecycle
        from vultron.core.states.embargo_register import RegisterTrigger
        from vultron.errors import VultronInvalidStateTransitionError

        apply_step = EmbargoLifecycle._apply_register_step

        def _refuse_activate(
            self: EmbargoLifecycle,
            case: VulnerabilityCase,
            changes: list[RegisterChange],
            **kwargs: Any,
        ) -> bool:
            if any(c.trigger is RegisterTrigger.ACTIVATE for c in changes):
                raise VultronInvalidStateTransitionError("forced failure")
            return apply_step(self, case, changes, **kwargs)

        dl = self._store()
        monkeypatch.setattr(
            EmbargoLifecycle, "_apply_register_step", _refuse_activate
        )
        terms = self._execute(
            make_payload, dl, sender_days=self._SENDER_END_DAYS
        )
        assert dl.list_objects("VulnerabilityCase") == []
        assert dl.list_objects("CaseLedgerEntry") == []

        # The same activity again: the redelivery carries the same terms.
        monkeypatch.setattr(
            EmbargoLifecycle, "_apply_register_step", apply_step
        )
        again, _ = self._run(
            make_payload, dl, sender_days=self._SENDER_END_DAYS, terms=terms
        )

        assert again.current_status.em.state == EM.ACTIVE
        assert again.active_embargo_id == terms.id_

    @pytest.mark.spec("EP-04-004")
    def test_an_expired_proposal_is_no_proposal(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """Terms that have already run out do not stop the case; the owner's
        default applies and nothing is registered as a revision."""
        dl = self._store()
        case, terms = self._run(make_payload, dl, sender_days=-1)

        assert case.current_status.em.state == EM.ACTIVE
        assert case.active_embargo_id != terms.id_
        assert case.proposed_embargo_ids == []

    @pytest.mark.spec("EP-04-003")
    @pytest.mark.spec("CM-14-005")
    def test_contested_creation_leaves_vendor_and_reporter_as_signatories(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """Consent is seeded to the active terms even though a revision is
        pending: CM-14-005 seeds an AGREED row for the *active* embargo, and the
        revision registered inside ``InitializeDefaultEmbargoNode`` precedes
        those seeds (see notes/embargo-default-semantics.md)."""
        from vultron.core.models.case_participant import CaseParticipant

        dl = self._store()
        self._publish_owner_policy()
        case, _terms = self._run(
            make_payload, dl, sender_days=self._SENDER_END_DAYS
        )
        assert case.current_status.em.state == EM.REVISE

        signatories = {}
        for actor_uri in (_VENDOR_URI, _REPORTER_URI):
            pid = case.actor_participant_index[actor_uri]
            participant = dl.read(pid)
            assert isinstance(participant, CaseParticipant)
            signatories[actor_uri] = participant.is_signatory(
                case.active_embargo_id
            )
        assert signatories == {_VENDOR_URI: True, _REPORTER_URI: True}

    @pytest.mark.spec("EP-04-009")
    def test_terms_about_another_subject_are_no_proposal(
        self,
        make_payload: Callable[..., Any],
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """A proposal whose context is not this report is not terms for it:
        the case is created under the owner's default and nothing is
        registered, with the reason logged."""
        import logging

        dl = self._store()
        with caplog.at_level(logging.WARNING):
            case, terms = self._run(
                make_payload,
                dl,
                sender_days=self._SENDER_END_DAYS,
                terms_context="https://example.org/reports/someone-elses",
            )

        assert case.current_status.em.state == EM.ACTIVE
        assert case.active_embargo_id != terms.id_
        assert case.proposed_embargo_ids == []
        assert any(
            "not the proposal's report" in r.getMessage()
            for r in caplog.records
        )


# ---------------------------------------------------------------------------
# Outbound ordering: the case reaches a participant before its ledger entries
# ---------------------------------------------------------------------------


def _outbox_labels(dl: SqliteDataLayer) -> list[str]:
    """Describe the case-actor outbox as ``Verb(ObjectType)`` labels, in order."""
    labels: list[str] = []
    for activity_id in dl.outbox_list():
        activity = dl.read(activity_id)
        labels.append(
            f"{getattr(activity, 'type_', '?')}({_object_type(activity)})"
        )
    return labels


@pytest.mark.spec("CP-09-009")
@pytest.mark.spec("CM-14-011")
@pytest.mark.spec("CP-05-003")
def test_accept_and_create_are_queued_before_any_ledger_fanout(
    make_payload: Callable[..., Any],
) -> None:
    """Accept, then Create(VulnerabilityCase), then the ledger fan-out.

    The outbox is FIFO (OX-01-002), so enqueue order is wire order.  If the
    native ledger commits fan out first, every recipient receives
    ``Add(CaseLedgerEntry)`` for a case it does not hold yet, enters the
    pre-genesis path (SYNC-15), sends a ``Reject``, and the CASE_MANAGER
    replays the whole ledger — while ``Create(VulnerabilityCase)`` waits at
    the back of the queue.  That queue position is what timed out the rv and
    rcv-reject replica gates (#3033) and congested the CaseActor outbox in
    rcvcv (#2898).  CM-14-011's rationale states the rule: each recipient
    must hold the case object before any fan-out that references it.
    """
    from vultron.adapters.driven.sync_activity_adapter import (
        SyncActivityAdapter,
    )
    from vultron.core.use_cases.received.case_proposal import (
        CreateCaseProposalReceivedUseCase,
    )

    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=_CASE_ACTOR_URI)
    _seed_report(dl)
    event = _make_full_event(make_payload)
    run_in_act(
        CreateCaseProposalReceivedUseCase(
            dl,
            event,
            wire_render_port=As2WireRenderAdapter(),
            trigger_activity=TriggerActivityAdapter(dl),
            sync_port=SyncActivityAdapter(dl),
        )
    )

    labels = _outbox_labels(dl)
    announces = [lbl for lbl in labels if lbl == "Add(CaseLedgerEntry)"]

    # Not vacuous: without an injected sync port the fan-out is skipped and
    # any order assertion would pass trivially.
    assert len(announces) >= 2, (
        f"expected the native ledger fan-out to reach the outbox, got {labels}"
    )
    assert labels[:2] == [
        "Accept(CaseProposal)",
        "Create(VulnerabilityCase)",
    ], f"Accept and Create must head the outbox, got {labels}"
    assert labels[2:] == announces, (
        "every Add(CaseLedgerEntry) must follow Create(VulnerabilityCase),"
        f" got {labels}"
    )


@pytest.mark.spec("CP-09-009")
@pytest.mark.spec("CP-05-005")
@pytest.mark.spec("DL-02-004")
def test_a_genesis_commit_failure_queues_neither_accept_nor_create(
    make_payload: Callable[..., Any],
) -> None:
    """A failed genesis commit withholds the ``Accept`` and the ``Create``.

    The commit runs after the emits (CP-09-009), so the fan-out queues behind
    the ``Create``, but all of them are one act (ADR-0146): the failure rolls
    back the queued ``Accept`` and ``Create`` and the case,
    and the handler does not report APPLIED.  Delivery is told of neither
    activity, since the outbox monitor learns of a queued item only once the
    block commits (DL-02-004); a redelivery that succeeds wakes it.
    """
    from vultron.adapters.driven.sync_activity_adapter import (
        SyncActivityAdapter,
    )
    from vultron.core.use_cases.received.case_proposal import (
        CreateCaseProposalReceivedUseCase,
    )

    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=_CASE_ACTOR_URI)
    _seed_report(dl)
    woken: list[str] = []
    dl.set_enqueue_callback(woken.append)
    event = _make_full_event(make_payload)

    def _execute() -> HandlerResult:
        return run_in_act(
            CreateCaseProposalReceivedUseCase(
                dl,
                event,
                wire_render_port=As2WireRenderAdapter(),
                trigger_activity=TriggerActivityAdapter(dl),
                sync_port=SyncActivityAdapter(dl),
            )
        )

    with pytest.MonkeyPatch.context() as patch_ctx:
        fail_commits(patch_ctx)
        result = _execute()

    assert result.disposition is not HandlerDisposition.APPLIED, (
        "a failed genesis commit must not read as a successful case creation"
    )
    assert "genesis create_case ledger commit failed" in (result.reason or "")
    assert _outbox_labels(dl) == []
    assert dl.list_objects("Accept") == []
    assert woken == [], "delivery must not be told of a rolled-back Accept"
    _assert_nothing_of_the_case_is_left(dl)

    # Positive control: the same callback is woken once a creation commits.
    assert _execute().disposition is HandlerDisposition.APPLIED
    assert woken, "a committed creation wakes delivery"


class _WriterFault(RuntimeError):
    """An internal error raised inside one named status writer."""


@pytest.mark.spec("BT-25-001")
@pytest.mark.parametrize(
    ("writer", "vendor_owner"),
    [
        (
            "AddCaseActorParticipantNode.CreateParticipantStatus.RECEIVED",
            False,
        ),
        (
            "AddCaseActorParticipantNode.CreateParticipantStatus.ACCEPTED",
            False,
        ),
        ("AddOwnerParticipantNode.CreateParticipantStatus.RECEIVED", False),
        # A VENDOR owner's writer also records VF ``Vf`` (VP-03-002).
        ("AddOwnerParticipantNode.CreateParticipantStatus.RECEIVEDVf", True),
        ("AddReporterParticipantNode.CreateParticipantStatus.ACCEPTED", False),
    ],
)
def test_an_internal_error_in_a_bootstrap_status_writer_is_the_acts(
    make_payload: MakePayload,
    monkeypatch: pytest.MonkeyPatch,
    writer: str,
    vendor_owner: bool,
) -> None:
    """The writers are children of the act's tree, not a nested run.

    A nested run reported the writer's crash to its parent as a plain
    ``FAILURE``, which the parent turned into its own refusal.  As a child,
    the crash reaches the act's runner, which raises it rather than refusing
    the sender, and the act keeps none of the case (CLP-07-015).
    """
    from vultron.core.behaviors.case.nodes.participant.status import (
        CreateParticipantStatusNode,
    )

    original = CreateParticipantStatusNode._persist_status

    def _persist(
        self: CreateParticipantStatusNode, *args: Any, **kwargs: Any
    ) -> None:
        if self.name == writer:
            raise _WriterFault(f"{writer} broke")
        original(self, *args, **kwargs)

    monkeypatch.setattr(
        CreateParticipantStatusNode, "_persist_status", _persist
    )
    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=_CASE_ACTOR_URI)
    _seed_report(dl)

    from vultron.enums.roles import CVDRole

    roles = [CVDRole.VENDOR] if vendor_owner else None
    with pytest.raises(VultronBTInternalError, match=f"{writer} broke"):
        _run_full_bt(make_payload, dl, proposer_case_roles=roles)
    _assert_nothing_of_the_case_is_left(dl)
