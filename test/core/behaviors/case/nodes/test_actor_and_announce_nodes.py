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

"""Tests for AcceptCaseOwnershipTransferNode, SeedAnnouncedCaseNode,
and the CASE_MANAGER's stub Invite emit."""

from collections.abc import Callable, Iterator
from datetime import timedelta
from types import SimpleNamespace
from typing import Any, cast

import pytest
from py_trees.behaviour import Behaviour
from py_trees.common import Status

from test.support.act_runner import run_tree
from test.support.case_owner import CASE_OWNER_ID
from test.support.embargo_register import register
from test.support.future_dates import days_from_now
from test.support.ledger import committed_semantic_types, fail_commits
from test.support.objects import authored_at, make
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.sync_activity_adapter import SyncActivityAdapter
from vultron.adapters.driven.wire_render.as2 import As2WireRenderAdapter
from vultron.core.behaviors.act_key_scope import with_act_keys
from vultron.core.behaviors.act_keys import (
    CASE_ID as CASE_ID_KEY,
    INVITEE_ID as INVITEE_ID_KEY,
    SENDER_ID as SENDER_ID_KEY,
)
from vultron.core.behaviors.bridge import BTBridge, BTExecutionResult
from vultron.core.behaviors.case.nodes.announce import SeedAnnouncedCaseNode
from vultron.core.behaviors.case.nodes.case_copy_hold import HoldCaseCopyNode
from vultron.core.behaviors.case.nodes.owner_invite import (
    EmitOwnerDecidedStubInviteNode,
)
from vultron.core.behaviors.case.nodes.ownership_transfer import (
    AcceptCaseOwnershipTransferNode,
    AcceptRecordedOwnershipOfferNode,
)
from vultron.core.behaviors.embargo.proposal_index import (
    record_embargo_proposal_index,
)
from vultron.core.models._helpers import _as_id
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.embargo_consent import EmbargoConsent
from vultron.core.models.embargo_event import EmbargoEvent
from vultron.core.models.events import MessageSemantics
from vultron.core.models.events.actor import (
    AnnounceVulnerabilityCaseReceivedEvent,
)
from vultron.core.models.held_case_copy import HeldCaseCopy
from vultron.core.states.embargo_register import EmbargoRegisterStatus
from vultron.core.states.participant_embargo_consent import (
    EmbargoConsentState,
)
from vultron.enums.roles import CVDRole
from vultron.errors import (
    VultronBTInternalError,
    VultronValidationError,
    VultronWiringError,
)
from vultron.semantic_registry import extract_event
from vultron.wire.as2.factories import announce_vulnerability_case_activity
from vultron.wire.as2.vocab.objects.case_participant import as_CaseParticipant
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCase,
)

ACTOR_ID = "https://example.org/actors/owner"
NEW_OWNER_ID = "https://example.org/actors/coordinator"
CASE_ID = "https://example.org/cases/case-actor-node-01"
CASE_ID2 = "https://example.org/cases/case-announce-01"


@pytest.fixture
def store_for() -> Iterator[Callable[[str], SqliteDataLayer]]:
    """Factory: the store belonging to a given actor.

    Each test class here executes as a different actor, and a BT's store follows
    its executing actor (ADR-0073), so the store cannot be a single module-wide
    fixture. Classes override ``dl`` with the actor they run as.

    Explicitly closed: an unclosed sqlite3 connection is collected at an
    unpredictable moment and pytest promotes the resulting ResourceWarning to a
    failure via PytestUnraisableExceptionWarning.
    """
    created: list[SqliteDataLayer] = []

    def _make(actor_id: str) -> SqliteDataLayer:
        dl = SqliteDataLayer("sqlite:///:memory:", actor_id=actor_id)
        created.append(dl)
        return dl

    yield _make
    for dl in created:
        dl.close()


@pytest.fixture
def dl(store_for: Callable[[str], SqliteDataLayer]) -> SqliteDataLayer:
    """Default store: the new owner, whom most trees in this file execute as."""
    return store_for(NEW_OWNER_ID)


@pytest.fixture
def bridge(dl: SqliteDataLayer) -> BTBridge:
    return BTBridge(
        datalayer=dl,
        wire_render_port=As2WireRenderAdapter(),
        sync_port=SyncActivityAdapter(dl),
    )


# ---------------------------------------------------------------------------
# AcceptCaseOwnershipTransferNode
# ---------------------------------------------------------------------------


CAUSE_ID = "https://example.org/activities/ot-accepted-offer"


class TestAcceptCaseOwnershipTransferNode:
    """Unit tests for AcceptCaseOwnershipTransferNode.

    These run the node alone, as an actor that is not the case's
    CASE_MANAGER, to pin the role changes it writes; the ledger entries it
    commits for them are stubbed here and covered at the CASE_MANAGER by
    ``test/core/use_cases/received/test_ownership_transfer_replay.py``.
    """

    @pytest.fixture
    def bridge(self, dl: SqliteDataLayer) -> BTBridge:
        from unittest.mock import MagicMock

        from vultron.adapters.driven.trigger_activity_adapter import (
            TriggerActivityAdapter,
        )

        return BTBridge(
            datalayer=dl,
            trigger_activity=MagicMock(spec=TriggerActivityAdapter),
            wire_render_port=As2WireRenderAdapter(),
            sync_port=SyncActivityAdapter(dl),
        )

    @pytest.fixture(autouse=True)
    def _entries_stubbed(self) -> Iterator[None]:
        from unittest.mock import patch

        from vultron.core.behaviors.case.nodes.ownership_transfer import (
            _TransferCaseOwnershipNode,
        )

        with patch.object(
            _TransferCaseOwnershipNode, "_consequence_entries", return_value=[]
        ):
            yield

    @pytest.mark.spec("CM-21-002")
    def test_transfers_ownership(
        self, bridge: BTBridge, dl: SqliteDataLayer
    ) -> None:
        """Happy path: case.attributed_to updated to new_owner_id."""
        # The new owner is a participant: the Accept's guards admit only an
        # active transferee (CM-21-022), and the node refuses any other.
        participant = make(
            CaseParticipant,
            id_="https://example.org/participants/p-new-owner",
            attributed_to=NEW_OWNER_ID,
            context=CASE_ID,
            case_roles=[CVDRole.COORDINATOR],
        )
        dl.create(participant)
        case = make(
            as_VulnerabilityCase,
            id_=CASE_ID,
            name="OT Node Test",
            attributed_to=ACTOR_ID,
            actor_participant_index={NEW_OWNER_ID: participant.id_},
        )
        dl.create(case)
        tree = AcceptCaseOwnershipTransferNode(
            case_id=CASE_ID, new_owner_id=NEW_OWNER_ID, cause_id=CAUSE_ID
        )
        result = run_tree(bridge, tree=tree, actor_id=NEW_OWNER_ID)
        assert result.status == Status.SUCCESS
        refreshed = cast(Any, dl.read(CASE_ID))
        assert refreshed is not None
        owner = refreshed.attributed_to
        owner_id = (
            owner
            if isinstance(owner, str)
            else getattr(owner, "id_", str(owner))
        )
        assert owner_id == NEW_OWNER_ID

    @pytest.mark.spec("OID-01-006", "CM-21-024")
    def test_a_slash_spelled_new_owner_is_recorded_canonical(
        self, bridge: BTBridge, dl: SqliteDataLayer
    ) -> None:
        """The case's owner field takes the canonical spelling (#5919)."""
        participant = make(
            CaseParticipant,
            id_="https://example.org/participants/p-new-owner",
            attributed_to=NEW_OWNER_ID,
            context=CASE_ID,
            case_roles=[CVDRole.COORDINATOR],
        )
        dl.create(participant)
        case = make(
            as_VulnerabilityCase,
            id_=CASE_ID,
            name="OT Node Slash",
            attributed_to=ACTOR_ID,
            actor_participant_index={NEW_OWNER_ID: participant.id_},
        )
        dl.create(case)
        tree = AcceptCaseOwnershipTransferNode(
            case_id=CASE_ID,
            new_owner_id=f"{NEW_OWNER_ID}/",
            cause_id=CAUSE_ID,
        )

        result = run_tree(bridge, tree=tree, actor_id=NEW_OWNER_ID)

        assert result.status == Status.SUCCESS, result.feedback_message
        assert cast(Any, dl.read(CASE_ID)).attributed_to == NEW_OWNER_ID

    @pytest.mark.spec("BTND-09-004")
    @pytest.mark.parametrize(
        ("fault", "internal"),
        [
            (VultronWiringError("no act instant"), True),
            (VultronBTInternalError("entry build crashed"), True),
            (VultronValidationError("the entry's build was refused"), False),
        ],
        ids=["wiring-fault", "build-internal-error", "refused-build"],
    )
    def test_a_fault_recording_the_transfer_is_internal_not_a_refusal(
        self,
        bridge: BTBridge,
        dl: SqliteDataLayer,
        fault: Exception,
        internal: bool,
    ) -> None:
        """Our own fault recording the transfer leaves the tree (BTND-09-004).

        A missing act instant or a crash building the entries is ours, so
        the bridge flags it as internal; a refused build is still a plain
        ``FAILURE``.  Either way the case keeps its old owner.
        """
        from unittest.mock import patch

        from vultron.core.behaviors.case.nodes.ownership_transfer import (
            _TransferCaseOwnershipNode,
        )

        participant = make(
            CaseParticipant,
            id_="https://example.org/participants/p-new-owner",
            attributed_to=NEW_OWNER_ID,
            context=CASE_ID,
            case_roles=[CVDRole.COORDINATOR],
        )
        dl.create(participant)
        dl.create(
            make(
                as_VulnerabilityCase,
                id_=CASE_ID,
                name="OT Node Fault",
                attributed_to=ACTOR_ID,
                actor_participant_index={NEW_OWNER_ID: participant.id_},
            )
        )
        tree = AcceptCaseOwnershipTransferNode(
            case_id=CASE_ID, new_owner_id=NEW_OWNER_ID, cause_id=CAUSE_ID
        )

        with patch.object(
            _TransferCaseOwnershipNode,
            "_consequence_entries",
            side_effect=fault,
        ):
            result = run_tree(bridge, tree=tree, actor_id=NEW_OWNER_ID)

        assert result.status == Status.FAILURE
        assert result.internal_error is internal
        assert cast(Any, dl.read(CASE_ID)).attributed_to == ACTOR_ID

    def test_idempotent_when_already_owned(
        self, bridge: BTBridge, dl: SqliteDataLayer
    ) -> None:
        """SUCCESS without mutation when case already has the new owner."""
        case = make(
            as_VulnerabilityCase,
            id_=CASE_ID,
            name="OT Node Idempotent",
            attributed_to=NEW_OWNER_ID,
        )
        dl.create(case)
        tree = AcceptCaseOwnershipTransferNode(
            case_id=CASE_ID, new_owner_id=NEW_OWNER_ID, cause_id=CAUSE_ID
        )
        result = run_tree(bridge, tree=tree, actor_id=NEW_OWNER_ID)
        assert result.status == Status.SUCCESS

    def test_fails_when_case_not_found(
        self, bridge: BTBridge, dl: SqliteDataLayer
    ) -> None:
        """FAILURE when case is absent from DataLayer."""
        tree = AcceptCaseOwnershipTransferNode(
            case_id="https://example.org/cases/missing",
            new_owner_id=NEW_OWNER_ID,
            cause_id=CAUSE_ID,
        )
        result = run_tree(bridge, tree=tree, actor_id=NEW_OWNER_ID)
        assert result.status == Status.FAILURE

    @pytest.mark.spec("CM-21-001")
    @pytest.mark.spec("CM-21-004")
    @pytest.mark.spec("CM-21-022")
    def test_raises_when_the_new_owner_has_no_participant_record(
        self, bridge: BTBridge, dl: SqliteDataLayer
    ) -> None:
        """A new owner the case holds no record for is a fault, not a skip.

        Stripping the old owner without a record to grant ``CASE_OWNER`` to
        would leave the case with no owner, so the node raises before it
        changes anything: the bridge flags an internal error and the old
        owner, its role and ``attributed_to`` are untouched.
        """
        old_owner = make(
            CaseParticipant,
            id_="https://example.org/participants/p-old-owner",
            attributed_to=ACTOR_ID,
            context=CASE_ID,
            case_roles=[CVDRole.CASE_OWNER],
        )
        dl.create(old_owner)
        case = make(
            as_VulnerabilityCase,
            id_=CASE_ID,
            name="OT Node No New Owner",
            attributed_to=ACTOR_ID,
            actor_participant_index={ACTOR_ID: old_owner.id_},
        )
        dl.create(case)
        tree = AcceptCaseOwnershipTransferNode(
            case_id=CASE_ID, new_owner_id=NEW_OWNER_ID, cause_id=CAUSE_ID
        )

        result = run_tree(bridge, tree=tree, actor_id=NEW_OWNER_ID)

        assert result.status == Status.FAILURE
        assert result.internal_error is True
        refreshed = cast(Any, dl.read(CASE_ID))
        assert _as_id(refreshed.attributed_to) == ACTOR_ID
        stored_old_owner = cast(Any, dl.read(old_owner.id_))
        assert CVDRole.CASE_OWNER in stored_old_owner.case_roles

    @pytest.mark.spec("CM-21-002")
    @pytest.mark.spec("CM-21-022")
    def test_grants_the_role_to_a_new_owner_held_only_inline(
        self, bridge: BTBridge, dl: SqliteDataLayer
    ) -> None:
        """The node reads the new owner's record as the Accept's guard does.

        The active-transferee guard admits a record the case carries inline,
        so the node must find that record too, rather than raise after the
        Accept is ledgered and leave the transfer unapplied.
        """
        participant = make(
            CaseParticipant,
            id_="https://example.org/participants/p-inline-owner",
            attributed_to=NEW_OWNER_ID,
            context=CASE_ID,
            case_roles=[CVDRole.COORDINATOR],
        )
        case = make(
            as_VulnerabilityCase,
            id_=CASE_ID,
            name="OT Inline New Owner",
            attributed_to=ACTOR_ID,
            case_participants=[participant],
            actor_participant_index={NEW_OWNER_ID: participant.id_},
        )
        dl.create(case)
        assert dl.read(participant.id_) is None
        tree = AcceptCaseOwnershipTransferNode(
            case_id=CASE_ID, new_owner_id=NEW_OWNER_ID, cause_id=CAUSE_ID
        )

        result = run_tree(bridge, tree=tree, actor_id=NEW_OWNER_ID)

        assert result.status == Status.SUCCESS, result.feedback_message
        stored = cast(Any, dl.read(participant.id_))
        assert stored is not None
        assert CVDRole.CASE_OWNER in stored.case_roles
        assert (
            _as_id(cast(Any, dl.read(CASE_ID)).attributed_to) == NEW_OWNER_ID
        )

    @pytest.mark.spec("CM-21-003")
    @pytest.mark.spec("CM-21-004")
    @pytest.mark.spec("CM-21-023")
    def test_strips_the_role_from_an_old_owner_held_only_inline(
        self, bridge: BTBridge, dl: SqliteDataLayer
    ) -> None:
        """The outgoing owner's record is read through the same lookup.

        An old owner the case carries only inline loses ``CASE_OWNER`` and
        its record is saved with the transfer, so the case is never left
        with two owners.
        """
        old_owner = make(
            CaseParticipant,
            id_="https://example.org/participants/p-inline-old-owner",
            attributed_to=ACTOR_ID,
            context=CASE_ID,
            case_roles=[CVDRole.CASE_OWNER],
        )
        new_owner = make(
            CaseParticipant,
            id_="https://example.org/participants/p-stored-new-owner",
            attributed_to=NEW_OWNER_ID,
            context=CASE_ID,
            case_roles=[CVDRole.COORDINATOR],
        )
        dl.create(new_owner)
        case = make(
            as_VulnerabilityCase,
            id_=CASE_ID,
            name="OT Inline Old Owner",
            attributed_to=ACTOR_ID,
            case_participants=[old_owner],
            actor_participant_index={
                ACTOR_ID: old_owner.id_,
                NEW_OWNER_ID: new_owner.id_,
            },
        )
        dl.create(case)
        assert dl.read(old_owner.id_) is None
        tree = AcceptCaseOwnershipTransferNode(
            case_id=CASE_ID, new_owner_id=NEW_OWNER_ID, cause_id=CAUSE_ID
        )

        result = run_tree(bridge, tree=tree, actor_id=NEW_OWNER_ID)

        assert result.status == Status.SUCCESS, result.feedback_message
        stored_old_owner = cast(Any, dl.read(old_owner.id_))
        assert stored_old_owner is not None
        assert CVDRole.CASE_OWNER not in stored_old_owner.case_roles
        stored_new_owner = cast(Any, dl.read(new_owner.id_))
        assert CVDRole.CASE_OWNER in stored_new_owner.case_roles
        assert (
            _as_id(cast(Any, dl.read(CASE_ID)).attributed_to) == NEW_OWNER_ID
        )

    @pytest.mark.spec("CM-21-011")
    def test_recorded_offer_node_fails_without_a_recorded_offer(
        self, bridge: BTBridge, dl: SqliteDataLayer
    ) -> None:
        """The recorded-Offer variant names no owner it cannot read, so it
        fails and leaves ownership unchanged rather than guessing one."""
        case = make(
            as_VulnerabilityCase,
            id_=CASE_ID,
            name="OT Node No Offer",
            attributed_to=ACTOR_ID,
        )
        dl.create(case)
        tree = AcceptRecordedOwnershipOfferNode(
            case_id=CASE_ID, offer_id="https://example.org/activities/none"
        )
        result = run_tree(bridge, tree=tree, actor_id=NEW_OWNER_ID)
        assert result.status == Status.FAILURE
        refreshed = cast(Any, dl.read(CASE_ID))
        assert _as_id(refreshed.attributed_to) == ACTOR_ID

    @pytest.mark.spec("CM-21-002")
    def test_grants_case_owner_role_to_participant(
        self, bridge: BTBridge, dl: SqliteDataLayer
    ) -> None:
        """New owner's participant record gains CVDRole.CASE_OWNER on transfer."""
        participant = make(
            CaseParticipant,
            id_="https://example.org/participants/p-new-owner",
            attributed_to=NEW_OWNER_ID,
            context=CASE_ID,
            case_roles=[CVDRole.COORDINATOR],
        )
        dl.create(participant)
        case = make(
            as_VulnerabilityCase,
            id_=CASE_ID,
            name="OT Role Grant Test",
            attributed_to=ACTOR_ID,
            actor_participant_index={
                NEW_OWNER_ID: participant.id_,
            },
        )
        dl.create(case)
        tree = AcceptCaseOwnershipTransferNode(
            case_id=CASE_ID, new_owner_id=NEW_OWNER_ID, cause_id=CAUSE_ID
        )
        result = run_tree(bridge, tree=tree, actor_id=NEW_OWNER_ID)
        assert result.status == Status.SUCCESS
        refreshed_participant = cast(Any, dl.read(participant.id_))
        assert refreshed_participant is not None
        assert CVDRole.CASE_OWNER in refreshed_participant.case_roles

    @pytest.mark.spec("CM-21-003")
    @pytest.mark.spec("CM-21-008")
    def test_strips_case_owner_role_from_previous_owner(
        self, bridge: BTBridge, dl: SqliteDataLayer
    ) -> None:
        """Previous owner's participant loses CVDRole.CASE_OWNER on transfer (CM-21-003)."""
        old_owner_participant = make(
            CaseParticipant,
            id_="https://example.org/participants/p-old-owner",
            attributed_to=ACTOR_ID,
            context=CASE_ID,
            case_roles=[CVDRole.CASE_OWNER, CVDRole.COORDINATOR],
        )
        new_owner_participant = make(
            CaseParticipant,
            id_="https://example.org/participants/p-new-owner",
            attributed_to=NEW_OWNER_ID,
            context=CASE_ID,
            case_roles=[CVDRole.COORDINATOR],
        )
        dl.create(old_owner_participant)
        dl.create(new_owner_participant)
        case = make(
            as_VulnerabilityCase,
            id_=CASE_ID,
            name="OT Role Strip Test",
            attributed_to=ACTOR_ID,
            actor_participant_index={
                ACTOR_ID: old_owner_participant.id_,
                NEW_OWNER_ID: new_owner_participant.id_,
            },
        )
        dl.create(case)
        tree = AcceptCaseOwnershipTransferNode(
            case_id=CASE_ID, new_owner_id=NEW_OWNER_ID, cause_id=CAUSE_ID
        )
        result = run_tree(bridge, tree=tree, actor_id=NEW_OWNER_ID)
        assert result.status == Status.SUCCESS
        refreshed_old = cast(Any, dl.read(old_owner_participant.id_))
        assert refreshed_old is not None
        assert CVDRole.CASE_OWNER not in refreshed_old.case_roles
        # Other roles are preserved — CM-21-003
        assert CVDRole.COORDINATOR in refreshed_old.case_roles

    @pytest.mark.spec("CM-21-001")
    @pytest.mark.spec("CM-21-023")
    def test_at_most_one_case_owner_after_transfer(
        self, bridge: BTBridge, dl: SqliteDataLayer
    ) -> None:
        """Exactly one participant holds CVDRole.CASE_OWNER after transfer (CM-21-001)."""
        old_owner_participant = make(
            CaseParticipant,
            id_="https://example.org/participants/p-old-owner",
            attributed_to=ACTOR_ID,
            context=CASE_ID,
            case_roles=[CVDRole.CASE_OWNER],
        )
        new_owner_participant = make(
            CaseParticipant,
            id_="https://example.org/participants/p-new-owner",
            attributed_to=NEW_OWNER_ID,
            context=CASE_ID,
            case_roles=[CVDRole.COORDINATOR],
        )
        dl.create(old_owner_participant)
        dl.create(new_owner_participant)
        case = make(
            as_VulnerabilityCase,
            id_=CASE_ID,
            name="OT At-Most-One Test",
            attributed_to=ACTOR_ID,
            actor_participant_index={
                ACTOR_ID: old_owner_participant.id_,
                NEW_OWNER_ID: new_owner_participant.id_,
            },
        )
        dl.create(case)
        tree = AcceptCaseOwnershipTransferNode(
            case_id=CASE_ID, new_owner_id=NEW_OWNER_ID, cause_id=CAUSE_ID
        )
        result = run_tree(bridge, tree=tree, actor_id=NEW_OWNER_ID)
        assert result.status == Status.SUCCESS
        all_participants = [
            cast(Any, dl.read(old_owner_participant.id_)),
            cast(Any, dl.read(new_owner_participant.id_)),
        ]
        owners = [
            p for p in all_participants if CVDRole.CASE_OWNER in p.case_roles
        ]
        assert len(owners) == 1
        assert owners[0].id_ == new_owner_participant.id_

    def test_atomic_rollback_on_save_failure(
        self, bridge: BTBridge, dl: SqliteDataLayer
    ) -> None:
        """Failed save_many leaves both participants unchanged (CM-21-004)."""
        from unittest.mock import patch

        old_owner_participant = make(
            CaseParticipant,
            id_="https://example.org/participants/p-old-owner",
            attributed_to=ACTOR_ID,
            context=CASE_ID,
            case_roles=[CVDRole.CASE_OWNER],
        )
        new_owner_participant = make(
            CaseParticipant,
            id_="https://example.org/participants/p-new-owner",
            attributed_to=NEW_OWNER_ID,
            context=CASE_ID,
            case_roles=[CVDRole.COORDINATOR],
        )
        dl.create(old_owner_participant)
        dl.create(new_owner_participant)
        case = make(
            as_VulnerabilityCase,
            id_=CASE_ID,
            name="OT Atomic Test",
            attributed_to=ACTOR_ID,
            actor_participant_index={
                ACTOR_ID: old_owner_participant.id_,
                NEW_OWNER_ID: new_owner_participant.id_,
            },
        )
        dl.create(case)

        # Patch save_many to raise, simulating a storage failure mid-commit.
        # BTBridge catches and logs the exception rather than re-raising it, so
        # we assert on DataLayer state — not on the raised exception.
        with patch.object(
            dl, "save_many", side_effect=RuntimeError("db down")
        ):
            tree = AcceptCaseOwnershipTransferNode(
                case_id=CASE_ID, new_owner_id=NEW_OWNER_ID, cause_id=CAUSE_ID
            )
            run_tree(bridge, tree=tree, actor_id=NEW_OWNER_ID)

        # Because save_many was never called, no write reached the DataLayer.
        # Both participants must be exactly as they were before the attempt.
        old_refreshed = cast(Any, dl.read(old_owner_participant.id_))
        new_refreshed = cast(Any, dl.read(new_owner_participant.id_))
        assert CVDRole.CASE_OWNER in old_refreshed.case_roles, (
            "CM-21-004: old owner should still hold CASE_OWNER after failed transfer"
        )
        assert CVDRole.CASE_OWNER not in new_refreshed.case_roles, (
            "CM-21-004: new owner must not gain CASE_OWNER from a failed transfer"
        )


def _owned_case(
    dl: SqliteDataLayer,
) -> tuple[CaseParticipant, CaseParticipant]:
    """A case ACTOR_ID owns, with NEW_OWNER_ID as a plain participant."""
    old = make(
        CaseParticipant,
        id_="https://example.org/participants/p-old-owner",
        attributed_to=ACTOR_ID,
        context=CASE_ID,
        case_roles=[CVDRole.CASE_OWNER],
    )
    new = make(
        CaseParticipant,
        id_="https://example.org/participants/p-new-owner",
        attributed_to=NEW_OWNER_ID,
        context=CASE_ID,
        case_roles=[CVDRole.COORDINATOR],
    )
    dl.create(old)
    dl.create(new)
    dl.create(
        make(
            as_VulnerabilityCase,
            id_=CASE_ID,
            name="OT Entries Test",
            attributed_to=ACTOR_ID,
            actor_participant_index={ACTOR_ID: old.id_, NEW_OWNER_ID: new.id_},
        )
    )
    return old, new


class TestTransferRecordsEachChange:
    """Every change has a committed entry, or none is made (CLP-07-013)."""

    @pytest.mark.spec("CLP-07-013")
    def test_without_the_trigger_port_nothing_is_written(
        self, bridge: BTBridge, dl: SqliteDataLayer
    ) -> None:
        """No entry can be built, so the transfer writes nothing (ARCH-15-001)."""
        old, new = _owned_case(dl)

        result = run_tree(
            bridge,
            tree=AcceptCaseOwnershipTransferNode(
                case_id=CASE_ID, new_owner_id=NEW_OWNER_ID, cause_id=CAUSE_ID
            ),
            actor_id=NEW_OWNER_ID,
        )

        assert result.status == Status.FAILURE
        assert result.internal_error is True
        assert _as_id(cast(Any, dl.read(CASE_ID)).attributed_to) == ACTOR_ID
        assert cast(Any, dl.read(old.id_)).has_role(CVDRole.CASE_OWNER)
        assert not cast(Any, dl.read(new.id_)).has_role(CVDRole.CASE_OWNER)

    def _transfer_with_commit(
        self,
        dl: SqliteDataLayer,
        monkeypatch: pytest.MonkeyPatch,
        raises: Exception | None,
    ) -> BTExecutionResult:
        """Run the transfer with each entry's commit refused, or raising *raises*."""
        from unittest.mock import MagicMock

        from vultron.adapters.driven.trigger_activity_adapter import (
            TriggerActivityAdapter,
        )

        port = MagicMock(spec=TriggerActivityAdapter)
        port.record_case_participant_updated.return_value = ("urn:x", "{}")
        bridge = BTBridge(datalayer=dl, trigger_activity=port)

        fail_commits(monkeypatch, raises=raises)
        return run_tree(
            bridge,
            tree=AcceptCaseOwnershipTransferNode(
                case_id=CASE_ID,
                new_owner_id=NEW_OWNER_ID,
                cause_id=CAUSE_ID,
            ),
            actor_id=NEW_OWNER_ID,
        )

    @pytest.mark.spec("CLP-07-013")
    def test_an_entry_that_does_not_commit_fails_the_transfer(
        self, dl: SqliteDataLayer, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        old, new = _owned_case(dl)

        result = self._transfer_with_commit(dl, monkeypatch, raises=None)

        assert result.status == Status.FAILURE
        assert result.internal_error is False
        # The entries commit before the change is saved: no change without
        # its entry (CLP-07-013).
        assert _as_id(cast(Any, dl.read(CASE_ID)).attributed_to) == ACTOR_ID
        assert cast(Any, dl.read(old.id_)).has_role(CVDRole.CASE_OWNER)
        assert not cast(Any, dl.read(new.id_)).has_role(CVDRole.CASE_OWNER)

    @pytest.mark.spec("BTND-09-004")
    def test_a_store_fault_committing_an_entry_is_internal_not_a_refusal(
        self, dl: SqliteDataLayer, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A plain ``RuntimeError`` from the store is not the ledger's refusal."""
        old, new = _owned_case(dl)

        result = self._transfer_with_commit(
            dl, monkeypatch, raises=RuntimeError("database is locked")
        )

        assert result.status == Status.FAILURE
        assert result.internal_error is True
        assert _as_id(cast(Any, dl.read(CASE_ID)).attributed_to) == ACTOR_ID
        assert cast(Any, dl.read(old.id_)).has_role(CVDRole.CASE_OWNER)
        assert not cast(Any, dl.read(new.id_)).has_role(CVDRole.CASE_OWNER)

    @pytest.mark.spec("CLP-07-013")
    @pytest.mark.spec("CM-21-004")
    def test_a_refused_case_entry_rolls_back_the_participant_entries(
        self, dl: SqliteDataLayer, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The case entry commits last; refusing it keeps no entry at all.

        The two participant entries commit first, in the node's one
        transaction, so the refusal rolls them back with the change, and the
        reason names the refused entry.
        """
        from vultron.adapters.driven.trigger_activity_adapter import (
            TriggerActivityAdapter,
        )

        old, new = _owned_case(dl)
        committed = fail_commits(monkeypatch, allowed=2)
        bridge = BTBridge(
            datalayer=dl,
            trigger_activity=TriggerActivityAdapter(dl),
            sync_port=SyncActivityAdapter(dl),
        )

        result = run_tree(
            bridge,
            tree=AcceptCaseOwnershipTransferNode(
                case_id=CASE_ID, new_owner_id=NEW_OWNER_ID, cause_id=CAUSE_ID
            ),
            actor_id=NEW_OWNER_ID,
        )

        assert result.status == Status.FAILURE
        assert result.internal_error is False
        assert len(committed) == 3, "the case entry was not tried third"
        assert "ledger commit failed for update_case_owner/" in (
            result.feedback_message
        )
        assert committed_semantic_types(dl, CASE_ID) == []
        assert _as_id(cast(Any, dl.read(CASE_ID)).attributed_to) == ACTOR_ID
        assert cast(Any, dl.read(old.id_)).has_role(CVDRole.CASE_OWNER)
        assert not cast(Any, dl.read(new.id_)).has_role(CVDRole.CASE_OWNER)

    @pytest.mark.spec("BTND-09-004")
    @pytest.mark.spec("CLP-07-013")
    def test_a_refused_case_entry_build_fails_and_keeps_no_entry(
        self, dl: SqliteDataLayer, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A refusal building the case entry is ``FAILURE``, not internal.

        The case entry is built after the participant entries commit; a
        refusal there (the seal refusing a carried object, say) fails the
        transfer as a participant entry's refused build does, with the
        refusal as its reason, and rolls back the participant entries.
        """
        from vultron.adapters.driven.trigger_activity_adapter import (
            TriggerActivityAdapter,
        )

        old, new = _owned_case(dl)

        def _refuse(*_args: object, **_kwargs: object) -> tuple[str, str]:
            raise VultronValidationError("the carried report is another copy")

        monkeypatch.setattr(
            TriggerActivityAdapter, "record_case_owner_updated", _refuse
        )
        bridge = BTBridge(
            datalayer=dl,
            trigger_activity=TriggerActivityAdapter(dl),
            sync_port=SyncActivityAdapter(dl),
        )

        result = run_tree(
            bridge,
            tree=AcceptCaseOwnershipTransferNode(
                case_id=CASE_ID, new_owner_id=NEW_OWNER_ID, cause_id=CAUSE_ID
            ),
            actor_id=NEW_OWNER_ID,
        )

        assert result.status == Status.FAILURE
        assert result.internal_error is False
        assert result.feedback_message == (
            "AcceptCaseOwnershipTransferNode: the carried report is another"
            " copy"
        )
        assert committed_semantic_types(dl, CASE_ID) == []
        assert _as_id(cast(Any, dl.read(CASE_ID)).attributed_to) == ACTOR_ID
        assert cast(Any, dl.read(old.id_)).has_role(CVDRole.CASE_OWNER)
        assert not cast(Any, dl.read(new.id_)).has_role(CVDRole.CASE_OWNER)

    @pytest.mark.spec("CLP-07-013")
    @pytest.mark.spec("BTND-09-004")
    def test_an_entry_that_cannot_be_built_is_internal_and_changes_nothing(
        self, dl: SqliteDataLayer
    ) -> None:
        """A build error is our own misuse, never a refusal; nothing changes.

        ``VultronActivityConstructionError`` is not a ``VultronRefusalError``,
        so it leaves the tree as internal, and the act keeps nothing.
        """
        from unittest.mock import MagicMock

        from vultron.adapters.driven.trigger_activity_adapter import (
            TriggerActivityAdapter,
        )
        from vultron.errors import VultronActivityConstructionError

        old, new = _owned_case(dl)
        port = MagicMock(spec=TriggerActivityAdapter)
        port.record_case_participant_updated.side_effect = (
            VultronActivityConstructionError("invalid arguments")
        )
        bridge = BTBridge(datalayer=dl, trigger_activity=port)

        result = run_tree(
            bridge,
            tree=AcceptCaseOwnershipTransferNode(
                case_id=CASE_ID, new_owner_id=NEW_OWNER_ID, cause_id=CAUSE_ID
            ),
            actor_id=NEW_OWNER_ID,
        )

        assert result.status == Status.FAILURE
        assert result.internal_error is True
        assert _as_id(cast(Any, dl.read(CASE_ID)).attributed_to) == ACTOR_ID
        assert cast(Any, dl.read(old.id_)).has_role(CVDRole.CASE_OWNER)
        assert not cast(Any, dl.read(new.id_)).has_role(CVDRole.CASE_OWNER)


# ---------------------------------------------------------------------------
# SeedAnnouncedCaseNode
# ---------------------------------------------------------------------------


@pytest.fixture
def case() -> VulnerabilityCase:
    return make(
        as_VulnerabilityCase,
        attributed_to=CASE_OWNER_ID,
        id_=CASE_ID2,
        name="Seed Announce Test",
    )


def _owned(case: as_VulnerabilityCase) -> as_VulnerabilityCase:
    """*case* with an owner, so it names a ledger position (SYNC-16-005)."""
    return make(
        as_VulnerabilityCase,
        id_=case.id_,
        name=case.name,
        attributed_to=ACTOR_ID,
    )


def _announce_event_for(
    case: as_VulnerabilityCase,
) -> AnnounceVulnerabilityCaseReceivedEvent:
    activity = announce_vulnerability_case_activity(
        case, actor=ACTOR_ID, context=case.id_, at=authored_at()
    )
    event = extract_event(activity)
    assert event.semantic_type == MessageSemantics.ANNOUNCE_VULNERABILITY_CASE
    return cast(AnnounceVulnerabilityCaseReceivedEvent, event)


@pytest.fixture
def announce_event(
    case: VulnerabilityCase,
) -> AnnounceVulnerabilityCaseReceivedEvent:
    return _announce_event_for(case)


class TestSeedAnnouncedCaseNode:
    """Unit tests for SeedAnnouncedCaseNode."""

    @pytest.fixture
    def dl(
        self, store_for: Callable[[str], SqliteDataLayer]
    ) -> SqliteDataLayer:
        """This class executes as ACTOR_ID, so that is its store."""
        return store_for(ACTOR_ID)

    @pytest.mark.spec("CM-06-002")
    def test_saves_case_when_absent(
        self,
        bridge: BTBridge,
        dl: SqliteDataLayer,
        case: VulnerabilityCase,
        announce_event: AnnounceVulnerabilityCaseReceivedEvent,
    ) -> None:
        """MV-10-003: case is persisted when not yet in DataLayer."""
        assert dl.read(CASE_ID2) is None
        tree = SeedAnnouncedCaseNode(
            case_id=CASE_ID2, case_obj=case, request=announce_event
        )
        result = run_tree(
            bridge, tree=tree, actor_id=ACTOR_ID, activity=announce_event
        )
        assert result.status == Status.SUCCESS
        assert dl.read(CASE_ID2) is not None

    @pytest.mark.spec("PCR-02-004")
    @pytest.mark.spec("PCR-07-002")
    def test_replaces_a_case_already_present(
        self,
        bridge: BTBridge,
        dl: SqliteDataLayer,
        case: VulnerabilityCase,
        announce_event: AnnounceVulnerabilityCaseReceivedEvent,
    ) -> None:
        """PCR-02-004: a copy the guard admitted replaces the held case."""
        copy = _owned(case)
        dl.create(copy.model_copy(update={"name": "held case"}))
        tree = SeedAnnouncedCaseNode(
            case_id=CASE_ID2,
            case_obj=copy,
            request=announce_event,
        )
        result = run_tree(
            bridge, tree=tree, actor_id=ACTOR_ID, activity=announce_event
        )
        assert result.status == Status.SUCCESS
        assert cast(as_VulnerabilityCase, dl.read(CASE_ID2)).name == (
            "Seed Announce Test"
        )

    def test_replacing_a_held_case_logs_at_info(
        self,
        bridge: BTBridge,
        dl: SqliteDataLayer,
        case: VulnerabilityCase,
        announce_event: AnnounceVulnerabilityCaseReceivedEvent,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """Replacing a held case is a state change, so INFO (SL-04-007).

        The guard ahead of the node has judged the copy current by its
        ledger position (SYNC-16-006); the node replaces the case (PCR-02-004).
        """
        import logging

        copy = _owned(case)
        dl.create(copy)
        tree = SeedAnnouncedCaseNode(
            case_id=CASE_ID2,
            case_obj=copy,
            request=announce_event,
        )

        with caplog.at_level(logging.DEBUG):
            run_tree(
                bridge, tree=tree, actor_id=ACTOR_ID, activity=announce_event
            )

        replace_records = [
            r for r in caplog.records if "replacing case" in r.getMessage()
        ]
        assert replace_records, "Expected the replacement log entry"
        assert all(r.levelno == logging.INFO for r in replace_records)

    def test_persisted_case_has_no_inline_participants(
        self,
        bridge: BTBridge,
        dl: SqliteDataLayer,
        announce_event: AnnounceVulnerabilityCaseReceivedEvent,
    ) -> None:
        """Persisted VulnerabilityCase must not carry inline CaseParticipant objects.

        Regression for #2233 write path: _build_case_object materialises inline
        participants for delivery so that store_embedded_participants on the
        receiver side can project and persist them.  SeedAnnouncedCaseNode must
        normalise case_participants to string IDs *before* saving the case, so
        the stored row never carries stale inline snapshots that would freeze
        the RM state visible to update_participant_rm_state.
        """
        participant_id = f"{CASE_ID2}/participants/vendor-inline-001"
        actor_id = "https://example.org/actors/vendor-inline-001"

        # Simulate what _build_case_object produces: a case carrying a fully
        # materialised inline wire CaseParticipant rather than a bare string ID.
        inline_participant = make(
            as_CaseParticipant,
            id_=participant_id,
            attributed_to=actor_id,
            context=CASE_ID2,
        )
        case_with_inline = make(
            as_VulnerabilityCase,
            attributed_to=CASE_OWNER_ID,
            id_=CASE_ID2,
            name="Inline Participant Write-Path Test",
        )
        case_with_inline.actor_participant_index[actor_id] = participant_id
        case_with_inline.case_participants.append(inline_participant)

        tree = SeedAnnouncedCaseNode(
            case_id=CASE_ID2,
            case_obj=case_with_inline,
            request=announce_event,
        )
        result = run_tree(
            bridge, tree=tree, actor_id=ACTOR_ID, activity=announce_event
        )
        assert result.status == Status.SUCCESS

        stored = dl.read(CASE_ID2)
        assert isinstance(stored, VulnerabilityCase)
        for ref in stored.case_participants:
            assert isinstance(ref, str), (
                "Persisted case_participants must contain only string IDs; "
                f"found inline {type(ref).__name__!r} — write-path bug (#2233)"
            )
        # Standalone participant record must also exist
        assert dl.read(participant_id) is not None, (
            "Standalone CaseParticipant record must be stored alongside the case"
        )

    def _replace_with(
        self, bridge: BTBridge, copy: as_VulnerabilityCase
    ) -> None:
        event = _announce_event_for(copy)
        tree = SeedAnnouncedCaseNode(
            case_id=CASE_ID2, case_obj=copy, request=event
        )
        result = run_tree(bridge, tree=tree, actor_id=ACTOR_ID, activity=event)
        assert result.status == Status.SUCCESS

    @pytest.mark.spec("SYNC-19-001")
    @pytest.mark.spec("EP-09-007")
    @pytest.mark.parametrize("copy_first", [True, False])
    def test_a_copy_keeps_the_invite_this_replica_indexed(
        self,
        bridge: BTBridge,
        dl: SqliteDataLayer,
        case: VulnerabilityCase,
        copy_first: bool,
    ) -> None:
        """The index ends the same whether the copy or the Invite came first.

        The copy names the CASE_MANAGER's own index entry; this replica's
        entry names the relayed Invite it received, which keeps its place
        (EP-09-007), so arrival order does not change the index.
        """
        embargo_id = f"{CASE_ID2}/embargo_events/proposed"
        held = _owned(case).model_copy(
            update={"embargo_register": register(proposed=[embargo_id])}
        )
        copy = held.model_copy(
            update={
                "pending_embargo_proposal_index": {
                    embargo_id: "urn:proposer-invite"
                },
            }
        )
        dl.create(held)
        if copy_first:
            self._replace_with(bridge, copy)
        record_embargo_proposal_index(
            dl, CASE_ID2, embargo_id, "urn:relayed-invite"
        )
        if not copy_first:
            self._replace_with(bridge, copy)

        stored = dl.read_case(CASE_ID2)
        assert stored is not None
        assert stored.pending_embargo_proposal_index == {
            embargo_id: "urn:relayed-invite"
        }

    @pytest.mark.spec("EP-08-003")
    @pytest.mark.spec("EP-09-007")
    def test_a_copy_keeps_the_union_of_both_indexes_less_the_decided(
        self, bridge: BTBridge, dl: SqliteDataLayer, case: VulnerabilityCase
    ) -> None:
        """The held and copied entries merge; a decided proposal leaves.

        The copy brings an open entry the replica lacks, the replica holds
        one for an embargo the copy's register does not record yet, and one
        for a proposal the copy's register has activated.
        """
        decided = make(
            EmbargoEvent,
            id_=f"{CASE_ID2}/embargo_events/decided",
            context=CASE_ID2,
            end_time=days_from_now(45),
        )
        copied = f"{CASE_ID2}/embargo_events/copied"
        unrecorded = f"{CASE_ID2}/embargo_events/unrecorded"
        dl.create(
            _owned(case).model_copy(
                update={
                    "embargo_register": register(proposed=[decided]),
                    "pending_embargo_proposal_index": {
                        decided.id_: "urn:relayed-decided",
                        unrecorded: "urn:relayed-unrecorded",
                    },
                }
            )
        )

        self._replace_with(
            bridge,
            _owned(case).model_copy(
                update={
                    "embargo_register": register(
                        active=decided, proposed=[copied]
                    ),
                    "pending_embargo_proposal_index": {
                        copied: "urn:manager-copied"
                    },
                }
            ),
        )

        stored = dl.read_case(CASE_ID2)
        assert stored is not None
        assert stored.pending_embargo_proposal_index == {
            copied: "urn:manager-copied",
            unrecorded: "urn:relayed-unrecorded",
        }

    @pytest.mark.spec("VP-05-003")
    @pytest.mark.spec("CM-23-016")
    @pytest.mark.spec("PCR-02-004")
    @pytest.mark.parametrize(
        "holds_case", [True, False], ids=["replace", "seed"]
    )
    def test_a_copy_restarts_a_held_proposal_record_its_register_activated(
        self,
        bridge: BTBridge,
        dl: SqliteDataLayer,
        case: VulnerabilityCase,
        holds_case: bool,
    ) -> None:
        """The replica held the proposal's record; the copy shows the embargo
        activated a day later, and the record starts with that entry.

        Both paths restart it: replacing a held case, and seeding one the
        replica did not hold yet.
        """
        proposed_at = authored_at() - timedelta(days=2)
        accepted_at = proposed_at + timedelta(days=1)
        proposal = make(
            EmbargoEvent,
            id_=f"{CASE_ID2}/embargo_events/activated",
            context=CASE_ID2,
            start_time=proposed_at,
            end_time=days_from_now(45),
        )
        dl.create(proposal)
        if holds_case:
            dl.create(
                _owned(case).model_copy(
                    update={"embargo_register": register(proposed=[proposal])}
                )
            )

        self._replace_with(
            bridge,
            _owned(case).model_copy(
                update={
                    "embargo_register": [
                        proposal.with_register_state(
                            EmbargoRegisterStatus.ACTIVE,
                            start_time=accepted_at,
                        )
                    ]
                }
            ),
        )

        held = dl.read(proposal.id_)
        assert isinstance(held, EmbargoEvent)
        assert held.start_time == accepted_at

    @pytest.mark.spec("EP-08-003")
    @pytest.mark.spec("EP-08-004")
    def test_a_copy_whose_embargo_terminated_drops_every_index_entry(
        self, bridge: BTBridge, dl: SqliteDataLayer, case: VulnerabilityCase
    ) -> None:
        """Nothing is proposed once an embargo terminated, recorded or not."""
        ended = make(
            EmbargoEvent,
            id_=f"{CASE_ID2}/embargo_events/ended",
            context=CASE_ID2,
            end_time=days_from_now(45),
        )
        dl.create(
            _owned(case).model_copy(
                update={
                    "pending_embargo_proposal_index": {
                        f"{CASE_ID2}/embargo_events/unrecorded": "urn:relayed"
                    },
                }
            )
        )

        self._replace_with(
            bridge,
            _owned(case).model_copy(
                update={"embargo_register": register(terminated=ended)}
            ),
        )

        stored = dl.read_case(CASE_ID2)
        assert stored is not None
        assert stored.pending_embargo_proposal_index == {}

    def test_a_record_under_the_case_id_that_is_no_case_is_not_replaced(
        self, bridge: BTBridge, dl: SqliteDataLayer, case: VulnerabilityCase
    ) -> None:
        """The replacement raises rather than keep an empty index."""
        copy = _owned(case)
        dl.create(
            make(
                CaseParticipant,
                id_=CASE_ID2,
                attributed_to=ACTOR_ID,
                context=CASE_ID2,
            )
        )
        event = _announce_event_for(copy)
        tree = SeedAnnouncedCaseNode(
            case_id=CASE_ID2, case_obj=copy, request=event
        )

        result = run_tree(bridge, tree=tree, actor_id=ACTOR_ID, activity=event)

        assert result.status == Status.FAILURE
        assert not isinstance(dl.read(CASE_ID2), as_VulnerabilityCase)

    @pytest.mark.spec("EMB-18-003")
    def test_stores_the_inline_embargo_the_case_names(
        self, bridge: BTBridge, dl: SqliteDataLayer
    ) -> None:
        """An inline active embargo becomes a record this store can read."""
        embargo = make(
            EmbargoEvent,
            id_=f"{CASE_ID2}/embargo_events/inline",
            context=CASE_ID2,
            end_time=days_from_now(45),
        )
        case = make(
            as_VulnerabilityCase,
            attributed_to=CASE_OWNER_ID,
            id_=CASE_ID2,
            name="Inline Embargo",
            embargo_register=register(active=embargo),
        )
        event = _announce_event_for(case)
        tree = SeedAnnouncedCaseNode(
            case_id=CASE_ID2, case_obj=case, request=event
        )
        result = run_tree(bridge, tree=tree, actor_id=ACTOR_ID, activity=event)
        assert result.status == Status.SUCCESS
        assert isinstance(dl.read(embargo.id_), EmbargoEvent)
        assert dl.read(CASE_ID2) is not None

    @pytest.mark.spec("EMB-18-003")
    def test_refuses_a_case_naming_an_unheld_embargo(
        self, bridge: BTBridge, dl: SqliteDataLayer
    ) -> None:
        """A bare embargo id this store cannot read is refused, not seeded."""
        case = make(
            as_VulnerabilityCase,
            attributed_to=CASE_OWNER_ID,
            id_=CASE_ID2,
            name="Unheld Embargo",
            embargo_register=register(
                active=f"{CASE_ID2}/embargo_events/unheld"
            ),
        )
        event = _announce_event_for(case)
        tree = SeedAnnouncedCaseNode(
            case_id=CASE_ID2, case_obj=case, request=event
        )
        result = run_tree(bridge, tree=tree, actor_id=ACTOR_ID, activity=event)
        assert result.status == Status.FAILURE
        assert dl.read(CASE_ID2) is None

    @pytest.mark.spec("EMB-18-003")
    @pytest.mark.spec("SYNC-16-007")
    def test_refuses_to_hold_a_copy_naming_an_unheld_embargo(
        self, bridge: BTBridge, dl: SqliteDataLayer
    ) -> None:
        """A copy ahead of the chain is refused when it arrives, not held,
        so its adoption cannot fail on the embargo later."""
        case = make(
            as_VulnerabilityCase,
            attributed_to=CASE_OWNER_ID,
            id_=CASE_ID2,
            name="Unheld Embargo",
            embargo_register=register(
                active=f"{CASE_ID2}/embargo_events/unheld"
            ),
        )
        event = _announce_event_for(case)
        tree = HoldCaseCopyNode()
        result = run_tree(bridge, tree=tree, actor_id=ACTOR_ID, activity=event)
        assert result.status == Status.FAILURE
        assert "EMB-18-003" in result.feedback_message
        assert dl.read(HeldCaseCopy.build_id(CASE_ID2)) is None
        assert dl.read(CASE_ID2) is None

    @pytest.mark.spec("EMB-18-003")
    def test_refuses_a_reannounce_naming_an_unheld_embargo(
        self, bridge: BTBridge, dl: SqliteDataLayer, case: VulnerabilityCase
    ) -> None:
        """An already-held case is left as stored, participants included."""
        dl.create(case)
        participant_id = f"{CASE_ID2}/participants/reannounced"
        reannounced = make(
            as_VulnerabilityCase,
            attributed_to=CASE_OWNER_ID,
            id_=CASE_ID2,
            name="Re-announced",
            embargo_register=register(
                active=f"{CASE_ID2}/embargo_events/unheld"
            ),
            case_participants=[
                make(
                    as_CaseParticipant,
                    id_=participant_id,
                    attributed_to=ACTOR_ID,
                    context=CASE_ID2,
                    embargo_consents=[
                        EmbargoConsent(
                            embargo_id=f"{CASE_ID2}/embargo_events/unheld",
                            state=EmbargoConsentState.UNINVITED,
                        )
                    ],
                )
            ],
        )
        event = _announce_event_for(reannounced)
        tree = SeedAnnouncedCaseNode(
            case_id=CASE_ID2, case_obj=reannounced, request=event
        )
        result = run_tree(bridge, tree=tree, actor_id=ACTOR_ID, activity=event)
        assert result.status == Status.FAILURE
        stored = dl.read(CASE_ID2)
        assert isinstance(stored, VulnerabilityCase)
        assert stored.active_embargo is None
        assert dl.read(participant_id) is None


# ---------------------------------------------------------------------------
# The CASE_MANAGER's stub Invite for the Case Owner's Invite (ADR-0199)
# ---------------------------------------------------------------------------

INVITEE_ID = "https://example.org/actors/invitee-ac3"
AC3_CASE_ID = "https://example.org/cases/ac3-case"


#: The owner's Invite the stub Invite under test carries out.
_OWNER_INVITE_ID = "https://example.org/activities/owner-invite"


def _stub_emit(roles: list[str], *, credits_sender: bool) -> Behaviour:
    """The stub Invite emit, with the act's keys seeded (BTND-01-008)."""
    return with_act_keys(
        EmitOwnerDecidedStubInviteNode(roles, credits_sender=credits_sender),
        {
            CASE_ID_KEY: AC3_CASE_ID,
            INVITEE_ID_KEY: INVITEE_ID,
            SENDER_ID_KEY: NEW_OWNER_ID,
        },
    )


class TestStubInviteQueuesBeforeCommitting:
    """AC-3 (#3821): the emitting tree's commit is the Invite's only commit.

    The CASE_MANAGER builds the Invite, appends it to its outbox, then
    commits it, and the Invite carries no ``cc:`` copy back to the manager
    (CM-17-006, ADR-0109, ADR-0119).
    """

    @pytest.fixture
    def dl(
        self, store_for: Callable[[str], SqliteDataLayer]
    ) -> SqliteDataLayer:
        return store_for(ACTOR_ID)

    @pytest.mark.spec("CM-17-015")
    @pytest.mark.spec("CM-17-006")
    def test_invite_has_no_cc_and_is_appended_to_the_outbox_before_the_commit(
        self, dl: SqliteDataLayer, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from vultron.adapters.driven.trigger_activity_adapter import (
            TriggerActivityAdapter,
        )
        from vultron.core.models.case_ledger_entry import CaseLedgerEntry

        case = make(
            as_VulnerabilityCase,
            id_=AC3_CASE_ID,
            name="AC3 commit order",
            attributed_to=ACTOR_ID,
            stub_summary="Security issue — details shared after acceptance",
        )
        dl.create(case)

        def _invite_entries() -> list[CaseLedgerEntry]:
            return [
                e
                for e in dl.list_objects("CaseLedgerEntry")
                if isinstance(e, CaseLedgerEntry)
                and e.semantic_type == "invite_actor_to_case"
            ]

        ledger_at_append: list[list[str | None]] = []
        original_append = SqliteDataLayer.outbox_append

        def _spy(self_dl: SqliteDataLayer, activity_id: str) -> bool:
            ledger_at_append.append(
                [e.payload_snapshot.get("id") for e in _invite_entries()]
            )
            return original_append(self_dl, activity_id)

        monkeypatch.setattr(SqliteDataLayer, "outbox_append", _spy)

        # The Owner's Invite the stub carries out (CM-24-012), as the
        # received run places it.
        received = SimpleNamespace(
            activity_id=_OWNER_INVITE_ID, actor_id=NEW_OWNER_ID
        )
        result = run_tree(
            BTBridge(
                datalayer=dl,
                trigger_activity=TriggerActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(dl),
            ),
            tree=_stub_emit(["vendor"], credits_sender=True),
            actor_id=ACTOR_ID,
            activity=received,
        )
        assert result.status == Status.SUCCESS

        outbox = dl.outbox_list()
        assert len(outbox) == 1
        invite_id = outbox[0]
        invite = dl.read(invite_id)
        assert getattr(invite, "cc", None) in (None, [])
        assert getattr(invite, "actor", None) == ACTOR_ID
        assert getattr(invite, "attributed_to", None) == NEW_OWNER_ID
        assert getattr(invite, "in_reply_to", None) == _OWNER_INVITE_ID

        entries = _invite_entries()
        assert [e.payload_snapshot.get("id") for e in entries] == [invite_id]
        assert "cc" not in entries[0].payload_snapshot
        # The one append came before the entry was committed (ADR-0119).
        assert ledger_at_append == [[]]


class TestStubInviteRefusesAnUnheldCase:
    """The stub Invite's preview is built from the case, so the node builds
    none for a case this actor does not hold (CM-17-010, ADR-0205)."""

    @pytest.fixture
    def dl(
        self, store_for: Callable[[str], SqliteDataLayer]
    ) -> SqliteDataLayer:
        return store_for(ACTOR_ID)

    @pytest.mark.spec("CM-17-010")
    def test_fails_and_sends_nothing_without_the_case(
        self, dl: SqliteDataLayer
    ) -> None:
        from unittest.mock import MagicMock

        from vultron.adapters.driven.trigger_activity_adapter import (
            TriggerActivityAdapter,
        )

        factory = MagicMock(spec=TriggerActivityAdapter)
        bridge = BTBridge(
            datalayer=dl,
            trigger_activity=factory,
            wire_render_port=As2WireRenderAdapter(),
            sync_port=SyncActivityAdapter(dl),
        )
        result = run_tree(
            bridge,
            tree=_stub_emit(["vendor"], credits_sender=False),
            actor_id=ACTOR_ID,
        )

        assert result.status == Status.FAILURE
        assert AC3_CASE_ID in result.feedback_message, result.feedback_message
        factory.invite_actor_to_case.assert_not_called()
        assert dl.outbox_list() == []


# ---------------------------------------------------------------------------
# AC-5a / AC-5b: EmitProposeCaseOwnershipTransferNode and
#               EmitAcceptCaseOwnershipTransferNode BT-layer routing tests
# ---------------------------------------------------------------------------

_OT_OWNER_ID = "https://example.org/actors/ot-owner"
_OT_CASE_ACTOR_ID = "https://example.org/actors/ot-case-actor"
_OT_TRANSFEREE_ID = "https://example.org/actors/ot-transferee"
_OT_CASE_ID = "https://example.org/cases/ot-emit-test-01"


def _make_ot_case(dl: SqliteDataLayer) -> None:
    """Seed a case with a CASE_MANAGER participant so resolve_case_manager_id
    returns _OT_CASE_ACTOR_ID from _OT_CASE_ID."""
    from vultron.core.models.case_participant import CaseParticipant
    from vultron.enums.roles import CVDRole as _CVDRole
    from vultron.wire.as2.vocab.objects.vulnerability_case import (
        as_VulnerabilityCase as _VC,
    )

    case = make(
        _VC,
        id_=_OT_CASE_ID,
        name="OT Emit Test",
        attributed_to=_OT_OWNER_ID,
    )
    owner_p = make(
        CaseParticipant,
        id_=f"{_OT_CASE_ID}/participants/owner",
        attributed_to=_OT_OWNER_ID,
        context=_OT_CASE_ID,
        case_roles=[_CVDRole.CASE_OWNER],
    )
    ca_p = make(
        CaseParticipant,
        id_=f"{_OT_CASE_ID}/participants/case-actor",
        attributed_to=_OT_CASE_ACTOR_ID,
        context=_OT_CASE_ID,
        case_roles=[_CVDRole.CASE_MANAGER],
    )
    case.actor_participant_index[_OT_OWNER_ID] = owner_p.id_
    case.actor_participant_index[_OT_CASE_ACTOR_ID] = ca_p.id_
    case.case_participants.append(owner_p.id_)
    case.case_participants.append(ca_p.id_)
    dl.create(case)
    dl.create(owner_p)
    dl.create(ca_p)


class TestEmitOwnershipTransferNodes:
    """AC-5a / AC-5b: Emit nodes address activities to the CaseActor (ADR-0053).

    The two tests execute as *different* actors — the offering owner and the
    accepting transferee — so each builds its own store rather than sharing one.
    Each seeds the case into its own replica, which is what actually holds in
    production: both parties have a replica naming the same CaseActor.
    """

    @pytest.mark.spec("CM-21-005", "DL-08-003")
    def test_emit_offer_to_is_case_actor_id(
        self, store_for: Callable[[str], SqliteDataLayer]
    ) -> None:
        """AC-5a: EmitProposeCaseOwnershipTransferNode sets to=[case_actor_id]."""
        dl = store_for(_OT_OWNER_ID)
        from vultron.adapters.driven.trigger_activity_adapter import (
            TriggerActivityAdapter,
        )
        from vultron.core.behaviors.case.nodes.ownership_transfer import (
            EmitProposeCaseOwnershipTransferNode,
        )

        _make_ot_case(dl)

        captured: dict = {}
        node = EmitProposeCaseOwnershipTransferNode(
            case_id=_OT_CASE_ID,
            transferee_id=_OT_TRANSFEREE_ID,
            captured=captured,
        )
        bridge = BTBridge(
            datalayer=dl,
            trigger_activity=TriggerActivityAdapter(dl),
            wire_render_port=As2WireRenderAdapter(),
            sync_port=SyncActivityAdapter(dl),
        )
        result = run_tree(bridge, tree=node, actor_id=_OT_OWNER_ID)

        assert result.status == Status.SUCCESS, (
            f"EmitProposeCaseOwnershipTransferNode must succeed; feedback: {node.feedback_message}"
        )
        activity = captured.get("activity", {})
        # ADR-0053 / CM-21-005: the proposal is routed to the CaseActor, not
        # the transferee.
        assert _OT_CASE_ACTOR_ID in activity.get("to", []), (
            f"proposal must be addressed to the CaseActor ({_OT_CASE_ACTOR_ID}); "
            f"got to={activity.get('to')!r}"
        )
        # CM-24-010, ADR-0109: the owner sends its own proposal, naming no
        # one else as its author; the CASE_MANAGER's Offer is the delegated
        # emit (ADR-0148).
        assert activity.get("actor") == _OT_OWNER_ID
        assert "attributedTo" not in activity
        # Queued in the owner's own outbox, not the CASE_MANAGER's.
        assert activity["id"] in dl.outbox_list()
        # The Owner's own Offer of the case names the transferee as its
        # target, carried inline as an Actor, never a bare id (DL-08-003,
        # ADR-0199).
        assert activity.get("type") == "Offer"
        assert activity.get("object", {}).get("type") == "VulnerabilityCase"
        assert activity.get("to") == [_OT_CASE_ACTOR_ID]
        target = activity.get("target")
        assert isinstance(target, dict), (
            f"the Owner's Offer must carry the transferee inline; got {target!r}"
        )
        assert target.get("id") == _OT_TRANSFEREE_ID, (
            f"the Owner's Offer must name the transferee ({_OT_TRANSFEREE_ID});"
            f" got target={target!r}"
        )

    @pytest.mark.spec("CM-21-005")
    @pytest.mark.spec("PCR-08-011")
    def test_emit_offer_with_no_case_manager_sends_nothing(
        self, store_for: Callable[[str], SqliteDataLayer]
    ) -> None:
        """The Owner's Offer has the transferee's shape, so a case with no
        CASE_MANAGER to address fails the emit rather than reach the
        transferee directly (CM-24-014)."""
        dl = store_for(_OT_OWNER_ID)
        from vultron.adapters.driven.trigger_activity_adapter import (
            TriggerActivityAdapter,
        )
        from vultron.core.behaviors.case.nodes.ownership_transfer import (
            EmitProposeCaseOwnershipTransferNode,
        )

        node = EmitProposeCaseOwnershipTransferNode(
            case_id=_OT_CASE_ID, transferee_id=_OT_TRANSFEREE_ID
        )
        bridge = BTBridge(
            datalayer=dl,
            trigger_activity=TriggerActivityAdapter(dl),
            wire_render_port=As2WireRenderAdapter(),
            sync_port=SyncActivityAdapter(dl),
        )
        result = run_tree(bridge, tree=node, actor_id=_OT_OWNER_ID)

        assert result.status == Status.FAILURE
        # Our own case lacks its CASE_MANAGER: an internal error (#6922).
        assert result.internal_error is True
        assert "CASE_MANAGER" in result.feedback_message
        assert dl.outbox_list() == []

    @pytest.mark.spec("CM-21-006")
    def test_emit_accept_to_is_case_actor_id(
        self, store_for: Callable[[str], SqliteDataLayer]
    ) -> None:
        """AC-5b: EmitAcceptCaseOwnershipTransferNode sets to=[case_actor_id].

        Uses a mock TriggerActivityAdapter to capture the ``to`` kwarg that
        the node passes to ``accept_case_ownership_transfer()``.  The node
        resolves the CaseActor via ``resolve_case_manager_id`` *before*
        calling the factory, so the mock's call_args faithfully records the
        routing decision (ADR-0053 / CM-21-006).
        """
        dl = store_for(_OT_TRANSFEREE_ID)
        from unittest.mock import MagicMock

        from vultron.adapters.driven.trigger_activity_adapter import (
            TriggerActivityAdapter,
        )
        from vultron.core.behaviors.case.nodes.ownership_transfer import (
            EmitAcceptCaseOwnershipTransferNode,
        )

        _make_ot_case(dl)

        _accept_id = "https://example.org/activities/ot-accept-mock-01"
        mock_factory = MagicMock(spec=TriggerActivityAdapter)
        mock_factory.accept_case_ownership_transfer.return_value = (
            _accept_id,
            {"id": _accept_id, "type": "Accept", "to": [_OT_CASE_ACTOR_ID]},
        )

        # The case is the act's: the trigger's Offer lookup publishes it
        # (BTND-01-008, BT-25-009).
        node = EmitAcceptCaseOwnershipTransferNode(
            offer_id="https://example.org/activities/ot-offer-01",
        )
        bridge = BTBridge(
            datalayer=dl,
            trigger_activity=mock_factory,
            wire_render_port=As2WireRenderAdapter(),
            sync_port=SyncActivityAdapter(dl),
        )
        result = run_tree(
            bridge,
            tree=with_act_keys(node, {CASE_ID_KEY: _OT_CASE_ID}),
            actor_id=_OT_TRANSFEREE_ID,
        )

        assert result.status == Status.SUCCESS, (
            f"EmitAcceptCaseOwnershipTransferNode must succeed; feedback: {node.feedback_message}"
        )
        mock_factory.accept_case_ownership_transfer.assert_called_once()
        call_kwargs = mock_factory.accept_case_ownership_transfer.call_args
        to_arg = call_kwargs.kwargs.get("to") or (
            call_kwargs.args[2] if len(call_kwargs.args) > 2 else None
        )
        # ADR-0053 / CM-21-006: Accept is routed to the CaseActor.
        assert to_arg is not None, (
            "to= must be passed to accept_case_ownership_transfer"
        )
        assert _OT_CASE_ACTOR_ID in to_arg, (
            f"Accept must be addressed to the CaseActor ({_OT_CASE_ACTOR_ID}); "
            f"got to={to_arg!r}"
        )
