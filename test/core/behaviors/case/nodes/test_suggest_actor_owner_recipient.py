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

"""The CaseActor's Case Owner DMs must reach the owner, not the CaseActor.

``EmitOfferCaseParticipantToOwnerNode`` and
``EmitNoteDuplicateRecommendationToOwnerNode`` run *as the CaseActor*, in the
CaseActor's own store (ADR-0073#peer-records-in-knowers-store).  A node that
read ``attributed_to`` there and called the result "the Case Owner" would
address the ``Offer(CaseParticipant)`` to the CaseActor itself whenever that
copy of the case names the CaseActor, and the owner would never see it.

``attributed_to`` names the CASE_OWNER (CP-09-001), but the nodes resolve the
owner from the ``CASE_OWNER`` participant role, the authoritative record
(CM-21-024).  These tests seed a store whose ``attributed_to`` names the
CaseActor, so a node that reads ``attributed_to`` first fails here.
The defect only ever surfaced in the rcvcv Docker scenario, as a chain of five
failures starting at "Offer(CaseParticipant) for V2 arrived in C1's DataLayer"
and ending with a 422 from ``accept-actor-recommendation``.
"""

from collections.abc import Iterator

import py_trees
import pytest
from py_trees.behaviour import Behaviour
from py_trees.common import Status

from test.support.act_runner import run_tree
from test.support.note_wire import assert_case_manager_note_recorded
from test.support.objects import make
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.sync_activity_adapter import SyncActivityAdapter
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.core.behaviors.bridge import BTBridge
from vultron.core.behaviors.case.nodes.suggest_actor.emit import (
    EmitNoteDuplicateRecommendationToOwnerNode,
    EmitOfferCaseParticipantToOwnerNode,
)
from vultron.core.behaviors.case_id_scope import with_case_id
from vultron.core.models.case_participant import CaseParticipant
from vultron.enums.roles import CVDRole
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCase,
)

CASE_ACTOR_ID = "https://example.org/actors/case-actor"
OWNER_ID = "https://example.org/actors/owner"
RECOMMENDER_ID = "https://example.org/actors/recommender"
RECOMMENDED_ID = "https://example.org/actors/recommended"
CASE_ID = "https://example.org/cases/suggest-actor-owner-01"
RECOMMENDATION_ID = "https://example.org/activities/offer-actor-01"


@pytest.fixture
def case_actor_dl() -> Iterator[SqliteDataLayer]:
    """The CaseActor's own store, closed explicitly.

    An unclosed sqlite3 connection is collected at an unpredictable moment and
    pytest promotes the resulting ResourceWarning to a failure.
    """
    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=CASE_ACTOR_ID)
    yield dl
    dl.close()


def _seed_case_actor_store(
    dl: SqliteDataLayer,
    *,
    with_owner_participant: bool = True,
    attributed_to: str = CASE_ACTOR_ID,
) -> None:
    """Seed the case in the CaseActor's own store.

    ``AddOwnerParticipantNode`` adds the report receiver as the
    ``CASE_OWNER`` participant.  *attributed_to* defaults to the CaseActor,
    so the CASE_OWNER participant is the only correct record of who owns the
    case and a node that reads ``attributed_to`` first fails.
    """
    case = make(
        as_VulnerabilityCase,
        id_=CASE_ID,
        name="Suggest-actor owner routing",
        attributed_to=attributed_to,
    )
    case_actor_p = make(
        CaseParticipant,
        id_=f"{CASE_ID}/participants/case-actor",
        attributed_to=CASE_ACTOR_ID,
        context=CASE_ID,
        case_roles=[CVDRole.CASE_MANAGER],
    )
    case.actor_participant_index[CASE_ACTOR_ID] = case_actor_p.id_
    case.case_participants.append(case_actor_p.id_)
    to_create = [case_actor_p]

    if with_owner_participant:
        owner_p = make(
            CaseParticipant,
            id_=f"{CASE_ID}/participants/owner",
            attributed_to=OWNER_ID,
            context=CASE_ID,
            case_roles=[CVDRole.CASE_OWNER, CVDRole.COORDINATOR],
        )
        case.actor_participant_index[OWNER_ID] = owner_p.id_
        case.case_participants.append(owner_p.id_)
        to_create.append(owner_p)

    dl.create(case)
    for participant in to_create:
        dl.create(participant)


def _run(
    dl: SqliteDataLayer, node: EmitOfferCaseParticipantToOwnerNode | Behaviour
) -> Status:
    """Execute *node* as the CaseActor against its own store."""
    bridge = BTBridge(
        datalayer=dl,
        trigger_activity=TriggerActivityAdapter(dl),
        sync_port=SyncActivityAdapter(dl),
    )
    return run_tree(bridge, tree=node, actor_id=CASE_ACTOR_ID).status


def _queued_recipients(dl: SqliteDataLayer, type_: str) -> list[str]:
    """Return the ``to`` recipients of every queued activity of *type_*.

    Reads the outbox rather than spying on the factory: the outbox is what the
    delivery loop actually walks, so a node that builds a correctly-addressed
    activity and then queues something else cannot pass.
    """
    recipients: list[str] = []
    for activity_id in dl.outbox_list():
        activity = dl.read(activity_id)
        if getattr(activity, "type_", None) != type_:
            continue
        recipients.extend(getattr(activity, "to", None) or [])
    return recipients


def _ref_id(value: object) -> object:
    """The id of *value*, inline or a bare id."""
    return getattr(value, "id_", value)


def _offer_node() -> EmitOfferCaseParticipantToOwnerNode:
    return EmitOfferCaseParticipantToOwnerNode(
        recommendation_id=RECOMMENDATION_ID,
        recommender_id=RECOMMENDER_ID,
        recommended_id=RECOMMENDED_ID,
        case_id=CASE_ID,
    )


def _note_node() -> py_trees.behaviour.Behaviour:
    return with_case_id(
        EmitNoteDuplicateRecommendationToOwnerNode(
            recommendation_id=RECOMMENDATION_ID,
            recommender_id=RECOMMENDER_ID,
            recommended_id=RECOMMENDED_ID,
        ),
        CASE_ID,
    )


class TestOfferCaseParticipantAddressesTheCaseOwner:
    @pytest.mark.spec("CM-16-004")
    def test_offer_goes_to_the_owner_not_the_emitting_case_actor(
        self, case_actor_dl: SqliteDataLayer
    ) -> None:
        """The regression, pinned: to=[owner], never to=[CaseActor].

        In CI this failed as "CHECK FAILED: Offer(CaseParticipant) for V2
        arrived in C1's DataLayer" — the activity was delivered, but to the
        CaseActor's own inbox.
        """
        _seed_case_actor_store(case_actor_dl)

        status = _run(case_actor_dl, _offer_node())

        assert status == Status.SUCCESS
        recipients = _queued_recipients(case_actor_dl, "Offer")
        assert recipients == [OWNER_ID], (
            "Offer(CaseParticipant) must be addressed to the CASE_OWNER"
            f" participant ({OWNER_ID}); got {recipients!r}"
        )
        assert CASE_ACTOR_ID not in recipients, (
            "the CaseActor must not DM itself — the Case Owner would never"
            " receive the membership decision it is required to make"
        )

    @pytest.mark.spec("CM-16-004")
    def test_offer_names_the_recommendation_in_in_reply_to_not_origin(
        self, case_actor_dl: SqliteDataLayer
    ) -> None:
        """The forward answers the recommender's ``Offer(Actor)``, so it names
        that Offer in ``inReplyTo`` and sets no ``origin``: ``origin`` says
        where something comes from, not what a message answers."""
        _seed_case_actor_store(case_actor_dl)

        assert _run(case_actor_dl, _offer_node()) == Status.SUCCESS

        offers = [
            activity
            for activity_id in case_actor_dl.outbox_list()
            if getattr(
                activity := case_actor_dl.read(activity_id), "type_", None
            )
            == "Offer"
        ]
        assert len(offers) == 1
        assert _ref_id(getattr(offers[0], "in_reply_to", None)) == (
            RECOMMENDATION_ID
        )
        assert getattr(offers[0], "origin", None) is None

    @pytest.mark.spec("CM-16-004")
    def test_falls_back_to_attributed_to_when_no_owner_participant(
        self, case_actor_dl: SqliteDataLayer
    ) -> None:
        """A store with no CASE_OWNER participant still resolves an owner.

        The Case Owner's *own* store is attributed to the owner (CM-02-008), so
        ``attributed_to`` remains a usable fallback there.
        """
        _seed_case_actor_store(
            case_actor_dl,
            with_owner_participant=False,
            attributed_to=OWNER_ID,
        )

        status = _run(case_actor_dl, _offer_node())

        assert status == Status.SUCCESS
        assert _queued_recipients(case_actor_dl, "Offer") == [OWNER_ID]

    @pytest.mark.spec("BT-17-016")
    @pytest.mark.spec("CM-16-004")
    def test_fails_when_the_only_candidate_is_the_emitting_actor(
        self, case_actor_dl: SqliteDataLayer
    ) -> None:
        """No resolvable owner is a hard failure, not a self-addressed DM.

        Returning FAILURE surfaces the misconfiguration at the emitting node
        (ARCH-15-001); self-delivery instead looks like success and strands the
        whole ADR-0026 chain three steps later.
        """
        _seed_case_actor_store(case_actor_dl, with_owner_participant=False)

        status = _run(case_actor_dl, _offer_node())

        assert status == Status.FAILURE
        assert _queued_recipients(case_actor_dl, "Offer") == []


class TestDuplicateRecommendationNoteAddressesTheCaseOwner:
    @pytest.mark.spec("CM-16-016")
    @pytest.mark.spec("CLP-10-001")
    @pytest.mark.spec("CLP-10-031")
    @pytest.mark.spec("CLP-10-071")
    def test_note_is_recorded_and_announced_to_the_owner(
        self, case_actor_dl: SqliteDataLayer
    ) -> None:
        """The CaseActor records the note for the owner, never DMs itself.

        The note is its own ``add_note_to_case`` entry, so the Case Owner
        learns of it from the entry's ``Add`` (SYNC-02-001, SYNC-02-003); a direct
        ``Add(Note)`` would be refused at the owner (HP-01-005, #4829).
        """
        _seed_case_actor_store(case_actor_dl)

        status = _run(case_actor_dl, _note_node())

        assert status == Status.SUCCESS
        note = assert_case_manager_note_recorded(case_actor_dl, CASE_ID)
        assert OWNER_ID in note["content"]
        recipients = _queued_recipients(case_actor_dl, "Add")
        assert OWNER_ID in recipients, recipients
        assert CASE_ACTOR_ID not in recipients, recipients

    @pytest.mark.spec("CM-16-016")
    @pytest.mark.spec("VAM-01-015")
    def test_note_travels_inline_on_the_add(
        self, case_actor_dl: SqliteDataLayer
    ) -> None:
        """The reinforcing-suggestion note rides inline on its Add(Note),
        naming the second recommender (CM-16-016, #4706)."""
        _seed_case_actor_store(case_actor_dl)

        assert _run(case_actor_dl, _note_node()) == Status.SUCCESS

        note = assert_case_manager_note_recorded(case_actor_dl, CASE_ID)
        assert RECOMMENDER_ID in note["content"]

    @pytest.mark.spec("CM-16-016")
    def test_a_refused_note_commit_is_an_internal_error(
        self, case_actor_dl: SqliteDataLayer, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The note is a MUST (CM-16-016), so a refused commit is not
        absorbed: the run fails as an internal error and nothing is attached.
        """
        from test.support.ledger import fail_commits
        from vultron.core.behaviors.sync import commit_tree

        fail_commits(monkeypatch, commit_tree)
        _seed_case_actor_store(case_actor_dl)

        result = run_tree(
            BTBridge(
                datalayer=case_actor_dl,
                trigger_activity=TriggerActivityAdapter(case_actor_dl),
                sync_port=SyncActivityAdapter(case_actor_dl),
            ),
            tree=_note_node(),
            actor_id=CASE_ACTOR_ID,
        )

        assert result.internal_error
        case = case_actor_dl.read_case(CASE_ID)
        assert case is not None
        assert case.notes == []

    @pytest.mark.spec("CM-16-008")
    def test_note_fails_when_the_only_candidate_is_the_emitting_actor(
        self, case_actor_dl: SqliteDataLayer
    ) -> None:
        _seed_case_actor_store(case_actor_dl, with_owner_participant=False)

        status = _run(case_actor_dl, _note_node())

        assert status == Status.FAILURE
        assert _queued_recipients(case_actor_dl, "Add") == []
