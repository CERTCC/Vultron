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

"""Unit tests for case status workflow nodes (submodule path).

Verifies CheckCaseStatusIdempotencyNode imported directly from the
submodule, and EmitCaseStatusUpdateNode.

Per issue #758 AC-1, AC-3.
"""

from datetime import datetime, timedelta
from types import SimpleNamespace

import py_trees
import pytest
from py_trees.common import Status

from test.support.act_clock import ACT_AT
from test.support.act_runner import run_tree
from test.support.embargo_register import stand_in
from test.support.objects import make
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.sync_activity_adapter import SyncActivityAdapter
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.adapters.driven.wire_render.as2 import As2WireRenderAdapter
from vultron.core.behaviors.act_key_scope import with_act_keys
from vultron.core.behaviors.act_keys import (
    CASE_ID as CASE_KEY,
    OBJECT_ID as OBJECT_KEY,
)
from vultron.core.behaviors.bridge import BTBridge
from vultron.core.behaviors.case_status_snapshot import (
    EmitCaseStatusUpdateNode,
)
from vultron.core.behaviors.status.nodes.case_status import (
    CheckCaseStatusIdempotencyNode,
)
from vultron.core.models.case import (
    VulnerabilityCase,
    VulnerabilityCase as CoreCase,
)
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.case_status import CaseStatus
from vultron.core.models.dimensions import PxaDimension
from vultron.core.models.embargo_termination import ThreatSignal
from vultron.core.models.participant_status import ParticipantStatus
from vultron.core.models.public_state_basis import (
    MadePublicBy,
    PublicStateBasis,
)
from vultron.core.states.cs import CS_pxa
from vultron.errors import VultronMissingActInstantError
from vultron.wire.as2.vocab.objects.case_status import as_CaseStatus
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCase,
)

ACTOR_ID = "https://example.org/actors/vendor"
CASE_ID = "https://example.org/cases/case-01"
STATUS_ID = "https://example.org/cases/case-01/statuses/s1"
STATUS2_ID = "https://example.org/cases/case-01/statuses/s2"


@pytest.fixture
def dl() -> SqliteDataLayer:
    return SqliteDataLayer(
        "sqlite:///:memory:",
        actor_id=ACTOR_ID,
    )


@pytest.fixture
def bridge(dl: SqliteDataLayer) -> BTBridge:
    return BTBridge(
        datalayer=dl,
        wire_render_port=As2WireRenderAdapter(),
        sync_port=SyncActivityAdapter(dl),
        trigger_activity=TriggerActivityAdapter(dl),
    )


@pytest.fixture
def case() -> VulnerabilityCase:
    # attributed_to triggers genesis_hash computation so ledger chain can bootstrap
    return make(
        as_VulnerabilityCase,
        id_=CASE_ID,
        name="Test Case",
        attributed_to=ACTOR_ID,
    )


@pytest.fixture
def status_obj() -> CaseStatus:
    return make(as_CaseStatus, id_=STATUS_ID, context=CASE_ID)


@pytest.fixture
def populated_dl(
    dl: SqliteDataLayer, case: VulnerabilityCase, status_obj: CaseStatus
) -> SqliteDataLayer:
    dl.create(case)
    dl.create(status_obj)
    return dl


@pytest.fixture
def populated_bridge(populated_dl: SqliteDataLayer) -> BTBridge:
    return BTBridge(
        datalayer=populated_dl,
        wire_render_port=As2WireRenderAdapter(),
        sync_port=SyncActivityAdapter(populated_dl),
        trigger_activity=TriggerActivityAdapter(populated_dl),
    )


# ---------------------------------------------------------------------------
# CheckCaseStatusIdempotencyNode
# ---------------------------------------------------------------------------


class TestCheckCaseStatusIdempotencyNode:
    def test_new_status_succeeds(self, populated_bridge: BTBridge) -> None:
        node = CheckCaseStatusIdempotencyNode(
            case_id=CASE_ID, status_id=STATUS_ID
        )
        result = run_tree(populated_bridge, tree=node, actor_id=ACTOR_ID)
        assert result.status == Status.SUCCESS

    def test_duplicate_status_fails_with_sentinel(
        self, populated_dl: SqliteDataLayer
    ) -> None:
        case = populated_dl.read(CASE_ID)
        assert isinstance(case, VulnerabilityCase)
        status = populated_dl.read(STATUS_ID)
        assert isinstance(status, CaseStatus)
        case.case_statuses.append(status)
        populated_dl.save(case)

        bridge = BTBridge(
            datalayer=populated_dl,
            wire_render_port=As2WireRenderAdapter(),
            sync_port=SyncActivityAdapter(populated_dl),
            trigger_activity=TriggerActivityAdapter(populated_dl),
        )
        node = CheckCaseStatusIdempotencyNode(
            case_id=CASE_ID, status_id=STATUS_ID
        )
        result = run_tree(bridge, tree=node, actor_id=ACTOR_ID)
        assert result.status == Status.FAILURE
        assert node.failed_as_repeat

    def test_missing_case_fails(self, bridge: BTBridge) -> None:
        node = CheckCaseStatusIdempotencyNode(
            case_id="https://example.org/cases/missing", status_id=STATUS_ID
        )
        result = run_tree(bridge, tree=node, actor_id=ACTOR_ID)
        assert result.status == Status.FAILURE

    @pytest.mark.spec("ARCH-15-001")
    def test_empty_string_case_id_returns_failure_with_diagnostic(
        self, bridge: BTBridge
    ) -> None:
        """Empty string case_id → FAILURE with a diagnostic mentioning absence."""
        node = CheckCaseStatusIdempotencyNode(case_id="", status_id=STATUS_ID)
        result = run_tree(bridge, tree=node, actor_id=ACTOR_ID)
        assert result.status == Status.FAILURE
        assert (
            "absent" in node.feedback_message.lower()
            or "case_id" in node.feedback_message.lower()
        )

    @pytest.mark.spec("ARCH-15-001")
    def test_none_case_id_returns_failure_with_diagnostic(
        self, bridge: BTBridge
    ) -> None:
        """None case_id → FAILURE with a diagnostic mentioning absence."""
        node = CheckCaseStatusIdempotencyNode(
            case_id=None, status_id=STATUS_ID
        )
        result = run_tree(bridge, tree=node, actor_id=ACTOR_ID)
        assert result.status == Status.FAILURE
        assert (
            "absent" in node.feedback_message.lower()
            or "case_id" in node.feedback_message.lower()
        )


# ---------------------------------------------------------------------------
# EmitCaseStatusUpdateNode — lives in vultron.core.behaviors.case_status_snapshot
# (shared with the embargo trees, BTND-04-005); tested here beside the
# AddCaseStatusToCase nodes it shares fixtures with.
# ---------------------------------------------------------------------------


def _case_status_entries(dl: SqliteDataLayer) -> list[CaseLedgerEntry]:
    """The case's committed ``add_case_status_to_case`` entries, in order."""
    return sorted(
        (
            obj
            for obj in dl.list_objects("CaseLedgerEntry")
            if isinstance(obj, CaseLedgerEntry)
            and obj.context == CASE_ID
            and obj.semantic_type == "add_case_status_to_case"
        ),
        key=lambda entry: entry.log_index,
    )


class TestEmitCaseStatusUpdateNode:
    @pytest.mark.spec("RSH-04-004")
    @pytest.mark.spec("RSH-04-006")
    @pytest.mark.spec("RSH-04-002")
    def test_happy_path_appends_new_case_status(
        self, populated_dl: SqliteDataLayer
    ) -> None:
        """SUCCESS: appends a new CaseStatus to case.case_statuses."""
        bridge = BTBridge(
            datalayer=populated_dl,
            wire_render_port=As2WireRenderAdapter(),
            sync_port=SyncActivityAdapter(populated_dl),
            trigger_activity=TriggerActivityAdapter(populated_dl),
        )
        case_before = populated_dl.read(CASE_ID)
        assert isinstance(case_before, CoreCase)
        initial_count = len(case_before.case_statuses)

        node = with_act_keys(EmitCaseStatusUpdateNode(), {CASE_KEY: CASE_ID})
        result = run_tree(bridge, tree=node, actor_id=ACTOR_ID)
        assert result.status == Status.SUCCESS

        case_after = populated_dl.read(CASE_ID)
        assert isinstance(case_after, CoreCase)
        assert len(case_after.case_statuses) == initial_count + 1

    @pytest.mark.spec("RSH-01-005")
    @pytest.mark.parametrize(
        ("case_pxa", "reported", "expected"),
        [
            # A forward move is adopted (#4956).
            (CS_pxa.pxa, CS_pxa.Pxa, CS_pxa.Pxa),
            (CS_pxa.Pxa, CS_pxa.PXA, CS_pxa.PXA),
            # A latch the report omits is kept (RSH-01-005).
            (CS_pxa.PXa, CS_pxa.Pxa, CS_pxa.PXa),
            # A mixed report adds its new latch and clears none.
            (CS_pxa.PxA, CS_pxa.PXa, CS_pxa.PXA),
            # An ephemeral pX is promoted on adoption (SM-09-003).
            (CS_pxa.pxa, CS_pxa.pXa, CS_pxa.PXa),
        ],
        ids=["forward", "multi-forward", "omitted", "mixed", "promoted"],
    )
    def test_reported_status_latches_are_added(
        self,
        dl: SqliteDataLayer,
        case: VulnerabilityCase,
        case_pxa: CS_pxa,
        reported: CS_pxa,
        expected: CS_pxa,
    ) -> None:
        """The committed CaseStatus adds the reported latches, clearing none."""
        case.case_statuses.append(
            make(
                as_CaseStatus,
                context=CASE_ID,
                pxa=PxaDimension(state=case_pxa),
            )
        )
        dl.create(case)
        report = make(
            ParticipantStatus,
            context=CASE_ID,
            case_status=make(
                CaseStatus, context=CASE_ID, pxa=PxaDimension(state=reported)
            ),
        )
        dl.create(report)
        node = with_act_keys(
            EmitCaseStatusUpdateNode(adopts_reported_status=True),
            {CASE_KEY: CASE_ID, OBJECT_KEY: report.id_},
        )
        result = run_tree(
            BTBridge(
                datalayer=dl,
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(dl),
                trigger_activity=TriggerActivityAdapter(dl),
            ),
            tree=node,
            actor_id=ACTOR_ID,
        )

        assert result.status == Status.SUCCESS
        stored = dl.read(CASE_ID)
        assert isinstance(stored, CoreCase)
        assert stored.current_status.pxa.state == expected
        entry = next(
            obj
            for obj in dl.list_objects("CaseLedgerEntry")
            if getattr(obj, "semantic_type", None) == "add_case_status_to_case"
        )
        assert isinstance(entry, CaseLedgerEntry)
        snapshot_object = entry.payload_snapshot["object"]
        assert snapshot_object["pxaState"] == expected.name

    def _adopt_basis(
        self,
        dl: SqliteDataLayer,
        case: VulnerabilityCase,
        author: str | None,
        *,
        who: MadePublicBy = MadePublicBy.SENDER,
        received_from: str | None = None,
    ) -> Status:
        """Adopt a ``Pxa`` report whose P basis states *who*, authored by
        *author*, received from *received_from* (``None``: outside any
        received run, so no ``/activity``)."""
        dl.create(case)
        report = make(
            ParticipantStatus,
            context=CASE_ID,
            attributed_to=author,
            case_status=make(
                CaseStatus,
                context=CASE_ID,
                pxa=PxaDimension(state=CS_pxa.Pxa),
                public_state_basis=[
                    PublicStateBasis(signal=ThreatSignal.P, made_public_by=who)
                ],
            ),
        )
        dl.create(report)
        node = with_act_keys(
            EmitCaseStatusUpdateNode(adopts_reported_status=True),
            {CASE_KEY: CASE_ID, OBJECT_KEY: report.id_},
        )
        return run_tree(
            BTBridge(
                datalayer=dl,
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(dl),
                trigger_activity=TriggerActivityAdapter(dl),
            ),
            tree=node,
            actor_id=ACTOR_ID,
            activity=(
                None
                if received_from is None
                else SimpleNamespace(actor_id=received_from)
            ),
        ).status

    def _adopted_basis(self, dl: SqliteDataLayer) -> list[PublicStateBasis]:
        stored = dl.read(CASE_ID)
        assert isinstance(stored, CoreCase)
        return stored.current_status.public_state_basis

    @staticmethod
    def _named(participant: str) -> list[PublicStateBasis]:
        return [
            PublicStateBasis(
                signal=ThreatSignal.P,
                made_public_by=MadePublicBy.PARTICIPANT,
                participant=participant,
            )
        ]

    @pytest.mark.spec("RSH-09-018")
    def test_the_adopted_status_names_the_author_not_the_relayer(
        self, dl: SqliteDataLayer, case: VulnerabilityCase
    ) -> None:
        """ "The sender" is the status's author, whose claim the basis is,
        the same actor the parse edge checks SDO-03-016 against."""
        relayer = "https://example.org/users/coordinator"
        author = "https://example.org/users/finder"

        status = self._adopt_basis(dl, case, author, received_from=relayer)

        assert status == Status.SUCCESS
        assert self._adopted_basis(dl) == self._named(author)

    @pytest.mark.spec("RSH-09-018")
    def test_the_adopted_status_names_the_received_sender_with_no_author(
        self, dl: SqliteDataLayer, case: VulnerabilityCase
    ) -> None:
        """A status with no author is named by who sent it, normalised."""
        sender = "https://example.org/users/coordinator"

        status = self._adopt_basis(dl, case, None, received_from=f"{sender}/")

        assert status == Status.SUCCESS
        assert self._adopted_basis(dl) == self._named(sender)

    @pytest.mark.spec("RSH-09-018")
    def test_the_adopted_status_names_the_reports_author_as_the_sender(
        self, dl: SqliteDataLayer, case: VulnerabilityCase
    ) -> None:
        """With no received activity, the report's author is its sender."""
        author = "https://example.org/users/finder"

        assert self._adopt_basis(dl, case, author) == Status.SUCCESS
        assert self._adopted_basis(dl) == self._named(author)

    @pytest.mark.spec("RSH-09-018")
    def test_a_basis_naming_no_sender_is_carried_with_no_sender_known(
        self, dl: SqliteDataLayer, case: VulnerabilityCase
    ) -> None:
        """A basis that does not say SENDER needs no sender to carry."""
        status = self._adopt_basis(dl, case, None, who=MadePublicBy.OUTSIDE)

        assert status == Status.SUCCESS
        assert self._adopted_basis(dl) == [
            PublicStateBasis(
                signal=ThreatSignal.P, made_public_by=MadePublicBy.OUTSIDE
            )
        ]

    @pytest.mark.spec("RSH-09-018")
    def test_a_sender_basis_with_no_sender_known_adopts_nothing(
        self, dl: SqliteDataLayer, case: VulnerabilityCase
    ) -> None:
        """ "The sender" naming no one is a broken record, never a guess."""
        before = len(case.case_statuses)

        assert self._adopt_basis(dl, case, None) == Status.FAILURE

        stored = dl.read(CASE_ID)
        assert isinstance(stored, CoreCase)
        assert len(stored.case_statuses) == before

    @pytest.mark.spec("CLP-07-013")
    @pytest.mark.spec("RSH-04-003")
    @pytest.mark.spec("RSH-04-009")
    def test_an_unchanged_status_is_not_committed_again(
        self, populated_dl: SqliteDataLayer, populated_bridge: BTBridge
    ) -> None:
        """A snapshot equal in EM and PXA to the last committed one is no
        change, so it is neither committed nor appended (#5123)."""
        node = with_act_keys(EmitCaseStatusUpdateNode(), {CASE_KEY: CASE_ID})
        first = run_tree(populated_bridge, tree=node, actor_id=ACTOR_ID)
        assert first.status == Status.SUCCESS
        after_first = populated_dl.read(CASE_ID)
        assert isinstance(after_first, CoreCase)

        again = with_act_keys(EmitCaseStatusUpdateNode(), {CASE_KEY: CASE_ID})
        second = run_tree(populated_bridge, tree=again, actor_id=ACTOR_ID)

        assert second.status == Status.SUCCESS
        assert len(_case_status_entries(populated_dl)) == 1
        after_second = populated_dl.read(CASE_ID)
        assert isinstance(after_second, CoreCase)
        assert len(after_second.case_statuses) == len(
            after_first.case_statuses
        )

    @pytest.mark.spec("CLP-07-013")
    @pytest.mark.spec("RSH-01-003")
    @pytest.mark.parametrize(
        ("reported", "commits"),
        [
            # The case already holds every latch the report sets.
            (CS_pxa.pxa, False),
            (CS_pxa.Pxa, False),
            # A new latch is a change.
            (CS_pxa.PXa, True),
        ],
        ids=["no-latch", "held-latch", "new-latch"],
    )
    def test_an_adopted_status_commits_only_a_pxa_change(
        self,
        populated_dl: SqliteDataLayer,
        populated_bridge: BTBridge,
        reported: CS_pxa,
        commits: bool,
    ) -> None:
        """A participant status that reports nothing new about P/X/A adds no
        CaseStatus entry (#5123)."""
        case = populated_dl.read(CASE_ID)
        assert isinstance(case, CoreCase)
        case.append_case_status(ACT_AT, pxa=CS_pxa.Pxa)
        populated_dl.save(case)
        first = run_tree(
            populated_bridge,
            tree=with_act_keys(
                EmitCaseStatusUpdateNode(), {CASE_KEY: CASE_ID}
            ),
            actor_id=ACTOR_ID,
        )
        assert first.status == Status.SUCCESS
        report = make(
            ParticipantStatus,
            context=CASE_ID,
            case_status=make(
                CaseStatus, context=CASE_ID, pxa=PxaDimension(state=reported)
            ),
        )
        populated_dl.create(report)

        result = run_tree(
            populated_bridge,
            tree=with_act_keys(
                EmitCaseStatusUpdateNode(adopts_reported_status=True),
                {CASE_KEY: CASE_ID, OBJECT_KEY: report.id_},
            ),
            actor_id=ACTOR_ID,
        )

        assert result.status == Status.SUCCESS
        assert len(_case_status_entries(populated_dl)) == (2 if commits else 1)

    @pytest.mark.spec("RF-08-005")
    @pytest.mark.spec("CM-24-023")
    def test_an_adopted_snapshot_names_the_status_that_caused_it(
        self, populated_dl: SqliteDataLayer, populated_bridge: BTBridge
    ) -> None:
        """The snapshot names the received status in ``inReplyTo``; one taken
        on a run with no received act, as on a trigger, names none."""
        from types import SimpleNamespace

        first = run_tree(
            populated_bridge,
            tree=with_act_keys(
                EmitCaseStatusUpdateNode(), {CASE_KEY: CASE_ID}
            ),
            actor_id=ACTOR_ID,
        )
        assert first.status == Status.SUCCESS
        report = make(
            ParticipantStatus,
            context=CASE_ID,
            case_status=make(
                CaseStatus,
                context=CASE_ID,
                pxa=PxaDimension(state=CS_pxa.PXa),
            ),
        )
        populated_dl.create(report)
        received = SimpleNamespace(
            activity_id="https://example.org/activities/add-status-1",
            actor_id="https://example.org/actors/reporter",
        )

        result = run_tree(
            populated_bridge,
            tree=with_act_keys(
                EmitCaseStatusUpdateNode(adopts_reported_status=True),
                {CASE_KEY: CASE_ID, OBJECT_KEY: report.id_},
            ),
            actor_id=ACTOR_ID,
            activity=received,
        )

        assert result.status == Status.SUCCESS
        own, adopted = _case_status_entries(populated_dl)
        assert "inReplyTo" not in own.payload_snapshot
        assert adopted.payload_snapshot["inReplyTo"] == received.activity_id

    @pytest.mark.spec("CLP-07-013")
    @pytest.mark.spec("RSH-04-002")
    def test_an_em_change_after_a_commit_is_committed(
        self, populated_dl: SqliteDataLayer, populated_bridge: BTBridge
    ) -> None:
        """The case's current status already carries the register's EM (the
        stamp, ADR-0122), so the change is measured against the last
        committed status, not the current one."""
        from vultron.core.models.embargo_register import RegisterChange
        from vultron.core.states.em import EM
        from vultron.core.states.embargo_register import RegisterTrigger

        first = run_tree(
            populated_bridge,
            tree=with_act_keys(
                EmitCaseStatusUpdateNode(), {CASE_KEY: CASE_ID}
            ),
            actor_id=ACTOR_ID,
        )
        assert first.status == Status.SUCCESS
        case = populated_dl.read(CASE_ID)
        assert isinstance(case, CoreCase)
        case.apply_embargo_register_step(
            [
                RegisterChange(
                    embargo_id="https://example.org/embargoes/e1",
                    trigger=RegisterTrigger.PROPOSE,
                    embargo=stand_in("https://example.org/embargoes/e1"),
                )
            ]
        )
        populated_dl.save(case)
        assert case.current_status.em.state is EM.PROPOSED

        result = run_tree(
            populated_bridge,
            tree=with_act_keys(
                EmitCaseStatusUpdateNode(), {CASE_KEY: CASE_ID}
            ),
            actor_id=ACTOR_ID,
        )

        assert result.status == Status.SUCCESS
        entries = _case_status_entries(populated_dl)
        assert len(entries) == 2
        assert entries[-1].payload_snapshot["object"]["emState"] == "PROPOSED"

    @pytest.mark.spec("CM-29-005")
    def test_snapshot_published_is_strictly_after_the_previous_status(
        self, populated_dl: SqliteDataLayer, populated_bridge: BTBridge
    ) -> None:
        """Two acts at one instant give their snapshots strictly rising times.

        Both acts run at an instant before the seeded status's time, so the
        clock has also stepped back: only the ``stamp_after`` bump keeps each
        snapshot after the status it follows, and the last appended stays
        current.
        """
        from vultron.core.models.embargo_register import RegisterChange
        from vultron.core.states.embargo_register import RegisterTrigger

        case = populated_dl.read(CASE_ID)
        assert isinstance(case, CoreCase)
        seeded = case.current_status
        pinned = seeded.published - timedelta(seconds=1)

        first = run_tree(
            populated_bridge,
            tree=with_act_keys(
                EmitCaseStatusUpdateNode(), {CASE_KEY: CASE_ID}
            ),
            actor_id=ACTOR_ID,
            at=pinned,
        )
        assert first.status == Status.SUCCESS
        case = populated_dl.read(CASE_ID)
        assert isinstance(case, CoreCase)
        case.apply_embargo_register_step(
            [
                RegisterChange(
                    embargo_id="https://example.org/embargoes/e1",
                    trigger=RegisterTrigger.PROPOSE,
                    embargo=stand_in("https://example.org/embargoes/e1"),
                )
            ]
        )
        populated_dl.save(case)
        second = run_tree(
            populated_bridge,
            tree=with_act_keys(
                EmitCaseStatusUpdateNode(), {CASE_KEY: CASE_ID}
            ),
            actor_id=ACTOR_ID,
            at=pinned,
        )
        assert second.status == Status.SUCCESS

        case = populated_dl.read(CASE_ID)
        assert isinstance(case, CoreCase)
        statuses = [s for s in case.case_statuses if isinstance(s, CaseStatus)]
        assert len(statuses) == 3
        times = [s.published for s in statuses]
        tick = timedelta(microseconds=1)
        assert times[1] == times[0] + tick
        assert times[2] == times[1] + tick
        assert case.current_status.id_ == statuses[-1].id_
        assert all(s.updated is None for s in statuses[1:])

    @pytest.mark.spec("CM-29-005")
    def test_snapshot_published_is_the_act_instant_when_it_is_later(
        self, populated_dl: SqliteDataLayer, populated_bridge: BTBridge
    ) -> None:
        """A snapshot after the seeded status takes the act's instant as is.

        The instant is a day past the seeded status's time, far from any
        clock read, so a node that stamped from the clock instead would not
        match it (ADR-0176).
        """
        case = populated_dl.read(CASE_ID)
        assert isinstance(case, CoreCase)
        at = case.current_status.published + timedelta(days=1)

        result = run_tree(
            populated_bridge,
            tree=with_act_keys(
                EmitCaseStatusUpdateNode(), {CASE_KEY: CASE_ID}
            ),
            actor_id=ACTOR_ID,
            at=at,
        )

        assert result.status == Status.SUCCESS
        case = populated_dl.read(CASE_ID)
        assert isinstance(case, CoreCase)
        assert case.current_status.published == at

    @pytest.mark.spec("CS-13-002")
    def test_a_missing_act_instant_appends_no_status(
        self,
        populated_dl: SqliteDataLayer,
        populated_bridge: BTBridge,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """The node stamps from the act's instant, through the one guard,
        never from the clock: when the guard finds none, the run fails and
        appends no status (ADR-0176, ARCH-10-001)."""

        def _missing(_self: object) -> datetime:
            raise VultronMissingActInstantError("no act instant")

        monkeypatch.setattr(
            EmitCaseStatusUpdateNode, "_require_act_instant", _missing
        )
        before = _case_status_entries(populated_dl)

        result = run_tree(
            populated_bridge,
            tree=with_act_keys(
                EmitCaseStatusUpdateNode(), {CASE_KEY: CASE_ID}
            ),
            actor_id=ACTOR_ID,
        )

        assert result.status == Status.FAILURE
        assert result.internal_error
        case = populated_dl.read(CASE_ID)
        assert isinstance(case, CoreCase)
        assert len(case.case_statuses) == 1
        assert _case_status_entries(populated_dl) == before

    @pytest.mark.spec("ARCH-15-001")
    @pytest.mark.parametrize(
        "carried",
        ["urn:uuid:by-reference", {"id": "urn:uuid:bad", "pxaState": "nope"}],
        ids=["not-inline", "malformed"],
    )
    def test_an_unreadable_committed_status_fails_and_writes_nothing(
        self,
        populated_dl: SqliteDataLayer,
        populated_bridge: BTBridge,
        carried: dict[str, str] | str,
    ) -> None:
        """A last committed status that cannot be read is a broken store, not
        a first status: the node fails and writes nothing (ARCH-15-001)."""
        first = run_tree(
            populated_bridge,
            tree=with_act_keys(
                EmitCaseStatusUpdateNode(), {CASE_KEY: CASE_ID}
            ),
            actor_id=ACTOR_ID,
        )
        assert first.status == Status.SUCCESS
        (entry,) = _case_status_entries(populated_dl)
        populated_dl.save(
            entry.model_copy(
                update={
                    "payload_snapshot": {
                        **entry.payload_snapshot,
                        "object": carried,
                    }
                }
            )
        )
        case = populated_dl.read(CASE_ID)
        assert isinstance(case, CoreCase)
        statuses_before = len(case.case_statuses)

        result = run_tree(
            populated_bridge,
            tree=with_act_keys(
                EmitCaseStatusUpdateNode(), {CASE_KEY: CASE_ID}
            ),
            actor_id=ACTOR_ID,
        )

        assert result.status == Status.FAILURE
        assert "Cannot read the committed CaseStatus" in (
            result.feedback_message or ""
        )
        assert len(_case_status_entries(populated_dl)) == 1
        after = populated_dl.read(CASE_ID)
        assert isinstance(after, CoreCase)
        assert len(after.case_statuses) == statuses_before

    @pytest.mark.spec("ARCH-15-001")
    @pytest.mark.spec("VM-08-003")
    def test_missing_trigger_activity_port_commits_and_persists_nothing(
        self, populated_dl: SqliteDataLayer
    ) -> None:
        """No port: no ``Add(CaseStatus)`` can be built, so nothing is written.

        The entry is the factory-built activity's sealed blob (VM-08-003); the
        missing port is a composition fault, and no status is appended without
        its entry.
        """
        case_before = populated_dl.read(CASE_ID)
        assert isinstance(case_before, CoreCase)
        initial_count = len(case_before.case_statuses)

        node = with_act_keys(EmitCaseStatusUpdateNode(), {CASE_KEY: CASE_ID})
        result = run_tree(
            BTBridge(
                datalayer=populated_dl,
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(populated_dl),
            ),
            tree=node,
            actor_id=ACTOR_ID,
        )

        assert result.status == Status.FAILURE
        assert result.internal_error is True
        case_after = populated_dl.read(CASE_ID)
        assert isinstance(case_after, CoreCase)
        assert len(case_after.case_statuses) == initial_count
        assert not [
            obj
            for obj in populated_dl.list_objects("CaseLedgerEntry")
            if getattr(obj, "semantic_type", None) == "add_case_status_to_case"
        ]

    @pytest.mark.spec("RSH-04-004")
    @pytest.mark.spec("RSH-04-006")
    def test_happy_path_commits_ledger_entry(
        self, populated_dl: SqliteDataLayer
    ) -> None:
        """SUCCESS: a CaseLedgerEntry with semantic_type='add_case_status_to_case' is committed."""
        bridge = BTBridge(
            datalayer=populated_dl,
            wire_render_port=As2WireRenderAdapter(),
            sync_port=SyncActivityAdapter(populated_dl),
            trigger_activity=TriggerActivityAdapter(populated_dl),
        )
        node = with_act_keys(EmitCaseStatusUpdateNode(), {CASE_KEY: CASE_ID})
        result = run_tree(bridge, tree=node, actor_id=ACTOR_ID)
        assert result.status == Status.SUCCESS

        entries = [
            obj
            for obj in populated_dl.list_objects("CaseLedgerEntry")
            if isinstance(obj, CaseLedgerEntry)
            and getattr(obj, "context", None) == CASE_ID
            and getattr(obj, "semantic_type", None)
            == "add_case_status_to_case"
        ]
        assert len(entries) >= 1, (
            "EmitCaseStatusUpdateNode must commit a CaseLedgerEntry"
            " with semantic_type='add_case_status_to_case'"
        )

    @pytest.mark.spec("ARCH-15-001")
    @pytest.mark.spec("RSH-01-003")
    @pytest.mark.parametrize(
        "reported_status_id",
        [
            pytest.param(
                "https://example.org/cases/case-01/statuses/absent",
                id="absent",
            ),
            # STATUS_ID holds a CaseStatus, not a ParticipantStatus.
            pytest.param(STATUS_ID, id="wrong-type"),
        ],
    )
    def test_unreadable_reported_status_commits_and_persists_nothing(
        self,
        populated_dl: SqliteDataLayer,
        populated_bridge: BTBridge,
        reported_status_id: str,
    ) -> None:
        """No ``ParticipantStatus`` at ``reported_status_id`` → an internal error.

        The append step stores the report before this node runs, so a missing
        one is a broken store.  Snapshotting the case's own P/X/A instead
        would report a dropped adoption as SUCCESS (ARCH-15-001, #4956).
        """
        case_before = populated_dl.read(CASE_ID)
        assert isinstance(case_before, CoreCase)
        initial_count = len(case_before.case_statuses)

        node = with_act_keys(
            EmitCaseStatusUpdateNode(adopts_reported_status=True),
            {CASE_KEY: CASE_ID, OBJECT_KEY: reported_status_id},
        )
        result = run_tree(populated_bridge, tree=node, actor_id=ACTOR_ID)

        assert result.status == Status.FAILURE
        # The append step's own record is missing: internal (#6922).
        assert result.internal_error is True
        assert reported_status_id in result.feedback_message
        case_after = populated_dl.read(CASE_ID)
        assert isinstance(case_after, CoreCase)
        assert len(case_after.case_statuses) == initial_count
        assert not [
            obj
            for obj in populated_dl.list_objects("CaseLedgerEntry")
            if getattr(obj, "semantic_type", None) == "add_case_status_to_case"
        ]

    @pytest.mark.spec("RSH-04-004")
    def test_missing_case_fails(self, bridge: BTBridge) -> None:
        """FAILURE when the case is not found in the DataLayer."""
        node = with_act_keys(
            EmitCaseStatusUpdateNode(),
            {CASE_KEY: "https://example.org/cases/nonexistent"},
        )
        result = run_tree(bridge, tree=node, actor_id=ACTOR_ID)
        assert result.status == Status.FAILURE

    @pytest.mark.spec("RSH-04-004")
    def test_attributed_to_set_on_new_status(
        self, populated_dl: SqliteDataLayer
    ) -> None:
        """The new CaseStatus has attributed_to set to the executing actor."""
        from vultron.core.models.case_status import CaseStatus

        bridge = BTBridge(
            datalayer=populated_dl,
            wire_render_port=As2WireRenderAdapter(),
            sync_port=SyncActivityAdapter(populated_dl),
            trigger_activity=TriggerActivityAdapter(populated_dl),
        )
        node = with_act_keys(EmitCaseStatusUpdateNode(), {CASE_KEY: CASE_ID})
        result = run_tree(bridge, tree=node, actor_id=ACTOR_ID)
        assert result.status == Status.SUCCESS

        case_after = populated_dl.read(CASE_ID)
        assert isinstance(case_after, CoreCase)
        latest = case_after.case_statuses[-1]
        if isinstance(latest, str):
            latest = populated_dl.read(latest)
        assert isinstance(latest, CaseStatus)
        assert latest.attributed_to == ACTOR_ID

    @pytest.mark.spec("ARCH-15-001")
    def test_empty_string_case_id_returns_failure_with_diagnostic(
        self, bridge: BTBridge
    ) -> None:
        """Empty string case_id → FAILURE with a diagnostic mentioning absence."""
        node = with_act_keys(EmitCaseStatusUpdateNode(), {CASE_KEY: ""})
        result = run_tree(bridge, tree=node, actor_id=ACTOR_ID)
        assert result.status == Status.FAILURE
        assert (
            "absent" in node.feedback_message.lower()
            or "case_id" in node.feedback_message.lower()
        )

    @pytest.mark.spec("ARCH-15-001")
    def test_none_case_id_returns_failure_with_diagnostic(
        self, bridge: BTBridge
    ) -> None:
        """None case_id → FAILURE with a diagnostic mentioning absence."""
        node = with_act_keys(EmitCaseStatusUpdateNode(), {CASE_KEY: None})
        result = run_tree(bridge, tree=node, actor_id=ACTOR_ID)
        assert result.status == Status.FAILURE
        assert (
            "absent" in node.feedback_message.lower()
            or "case_id" in node.feedback_message.lower()
        )

    @pytest.mark.spec("CLP-08-005")
    def test_inner_btbridge_inherits_is_leader_false_from_blackboard(
        self, populated_dl: SqliteDataLayer
    ) -> None:
        """Inner BTBridge must inherit is_leader=False from the blackboard.

        When an outer BTBridge.setup_tree() wrote is_leader=False (future
        multi-node cluster: this actor is a follower), the inner
        BTBridge(datalayer=...) created inside update() must inherit that
        guard and refuse to mint a ledger entry rather than defaulting to
        always-True (CLP-08-005).

        The node is invoked directly (bypassing the outer bridge's own guard)
        to isolate the inner-bridge behaviour.
        """
        bb = py_trees.blackboard.Client(name="test-outer-emit-leader")
        bb.register_key(key="datalayer", access=py_trees.common.Access.WRITE)
        bb.register_key(key="actor_id", access=py_trees.common.Access.WRITE)
        bb.register_key(key="is_leader", access=py_trees.common.Access.WRITE)
        bb.register_key(key="at", access=py_trees.common.Access.WRITE)
        bb.register_key(
            key="wire_render_port", access=py_trees.common.Access.WRITE
        )
        bb.register_key(
            key="trigger_activity_factory",
            access=py_trees.common.Access.WRITE,
        )
        bb.datalayer = populated_dl
        bb.actor_id = ACTOR_ID
        bb.is_leader = lambda: False
        # The act's instant an outer run would carry (ADR-0176), so the node
        # reaches the leader guard rather than failing on a missing /at.
        bb.at = ACT_AT
        bb.wire_render_port = As2WireRenderAdapter()
        bb.trigger_activity_factory = TriggerActivityAdapter(populated_dl)

        try:
            py_trees.blackboard.Blackboard.storage[CASE_KEY.path] = CASE_ID
            node = EmitCaseStatusUpdateNode()
            node.setup()
            node.initialise()
            result = node.update()
            assert result == Status.FAILURE
        finally:
            storage = py_trees.blackboard.Blackboard.storage
            for key in [
                "is_leader",
                "/is_leader",
                "at",
                "/at",
                "datalayer",
                "/datalayer",
                "actor_id",
                "/actor_id",
                CASE_KEY.path,
                "wire_render_port",
                "/wire_render_port",
                "trigger_activity_factory",
                "/trigger_activity_factory",
            ]:
                storage.pop(key, None)
