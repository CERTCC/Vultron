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
"""The lookups the embargo answer, withdraw and terminate triggers run first.

Each lookup records what it found in ``result_out`` and publishes the key
the trigger's nodes act on, or refuses with the trigger's own result
(BT-25-009).  What it records also names the act, which the tree forks on
when it ticks (BT-25-007): the case owner's accept is its activation unless
its row declined the proposal (MSM-07-037), and its reject is its rejection
of the proposal (ADR-0122).  The trigger use-case tests run them end to end;
these run each node alone, in the requesting actor's own store.
"""

from collections.abc import Callable, Mapping
from datetime import datetime, timedelta
from typing import cast

import py_trees
import pytest
from py_trees.common import Status

from test.core.behaviors.bt_harness import BlackboardKeyProbe
from test.support.act_runner import run_tree
from test.support.objects import make
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.core.behaviors.act_key_scope import with_act_keys
from vultron.core.behaviors.act_keys import (
    CASE_ID,
    EMBARGO_ID,
    PROPOSAL_ID,
    REQUESTED_TERMINATION,
    TERMINATION,
    ActKey,
)
from vultron.core.behaviors.bridge import BTBridge
from vultron.core.behaviors.bridge.result import BTExecutionResult
from vultron.core.behaviors.embargo.nodes import (
    EMBARGO_ACTIVATION_SEMANTIC_TYPE,
    EMBARGO_PROPOSAL_REJECTION_SEMANTIC_TYPE,
)
from vultron.core.behaviors.embargo.trigger_lookups import (
    FOUND_EMBARGO_TARGET_KEY,
    ChooseTriggerTerminationNode,
    FindEmbargoAcceptTargetNode,
    FindEmbargoRejectTargetNode,
    FindEmbargoToWithdrawNode,
    FoundEmbargoAnswer,
    FoundEmbargoTermination,
    FoundEmbargoWithdrawal,
)
from vultron.core.models._helpers import now_utc
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.embargo_consent import EmbargoConsent
from vultron.core.models.embargo_termination import EmbargoTermination
from vultron.core.models.events.base import MessageSemantics
from vultron.core.models.note import VultronNote
from vultron.core.states.participant_embargo_consent import (
    EmbargoConsentState,
)
from vultron.errors import (
    VultronInvalidStateTransitionError,
    VultronNotFoundError,
    VultronValidationError,
)
from vultron.wire.as2.vocab.base.objects.actors import as_Service

from .conftest import (
    _add_participant,
    _build_active_embargo_case,
    _case_with_open_proposal,
    _persist_actor,
)


def _run(
    dl: SqliteDataLayer,
    actor_id: str,
    node: py_trees.behaviour.Behaviour,
    seeds: Mapping[ActKey, object],
    key: str,
    at: datetime | None = None,
) -> tuple[BTExecutionResult, object]:
    """Run *node* with *seeds* as *actor_id*; read *key* as it left it."""
    probed, probe = BlackboardKeyProbe.after(with_act_keys(node, seeds), key)
    py_trees.blackboard.Blackboard.storage.clear()
    result = run_tree(
        BTBridge(datalayer=dl, trigger_activity=TriggerActivityAdapter(dl)),
        tree=probed,
        actor_id=actor_id,
        at=at,
    )
    return result, probe.value


# --- Accept and reject -------------------------------------------------------


@pytest.mark.spec("BT-25-009")
def test_the_owners_accept_is_its_activation_of_the_proposal(
    owner_actor_and_dl: tuple[as_Service, SqliteDataLayer],
) -> None:
    owner, dl = owner_actor_and_dl
    case, proposal_id = _case_with_open_proposal(dl, owner.id_)
    out: dict[str, object] = {}

    result, published = _run(
        dl,
        owner.id_,
        FindEmbargoAcceptTargetNode(out),
        {CASE_ID: case.id_, PROPOSAL_ID: proposal_id},
        EMBARGO_ID.name,
    )

    assert result.status == Status.SUCCESS, result.feedback_message
    found = out[FOUND_EMBARGO_TARGET_KEY]
    assert isinstance(found, FoundEmbargoAnswer)
    assert found.asserted_type == EMBARGO_ACTIVATION_SEMANTIC_TYPE
    assert found.invite_id == found.subject_id == proposal_id
    assert published == found.embargo_id
    assert found.embargo_id in case.proposed_embargo_ids


@pytest.mark.spec("BT-25-009")
def test_a_participants_accept_is_its_own_consent(
    finder_actor_and_dl: tuple[as_Service, SqliteDataLayer],
) -> None:
    finder, dl = finder_actor_and_dl
    owner = _persist_actor(dl, "Vendor Co")
    case, proposal_id = _case_with_open_proposal(dl, owner.id_)
    _add_participant(dl, case.id_, finder.id_)
    out: dict[str, object] = {}

    result, published = _run(
        dl,
        finder.id_,
        FindEmbargoAcceptTargetNode(out),
        {CASE_ID: case.id_},
        EMBARGO_ID.name,
    )

    assert result.status == Status.SUCCESS, result.feedback_message
    found = out[FOUND_EMBARGO_TARGET_KEY]
    assert isinstance(found, FoundEmbargoAnswer)
    assert (
        found.asserted_type
        == MessageSemantics.ACCEPT_INVITE_TO_EMBARGO_ON_CASE.value
    )
    assert found.invite_id == proposal_id
    assert published == found.embargo_id


@pytest.mark.spec("BT-25-009")
def test_the_owners_reject_is_its_rejection_of_the_proposal(
    owner_actor_and_dl: tuple[as_Service, SqliteDataLayer],
) -> None:
    owner, dl = owner_actor_and_dl
    case, proposal_id = _case_with_open_proposal(dl, owner.id_)
    out: dict[str, object] = {}

    result, published = _run(
        dl,
        owner.id_,
        FindEmbargoRejectTargetNode(out),
        {CASE_ID: case.id_, PROPOSAL_ID: proposal_id},
        EMBARGO_ID.name,
    )

    assert result.status == Status.SUCCESS, result.feedback_message
    found = out[FOUND_EMBARGO_TARGET_KEY]
    assert isinstance(found, FoundEmbargoAnswer)
    assert found.asserted_type == EMBARGO_PROPOSAL_REJECTION_SEMANTIC_TYPE
    assert published == found.embargo_id


@pytest.mark.spec("BT-25-009")
def test_a_participants_reject_is_its_own_answer(
    finder_actor_and_dl: tuple[as_Service, SqliteDataLayer],
) -> None:
    finder, dl = finder_actor_and_dl
    owner = _persist_actor(dl, "Vendor Co")
    case, proposal_id = _case_with_open_proposal(dl, owner.id_)
    _add_participant(dl, case.id_, finder.id_)
    out: dict[str, object] = {}

    result, _ = _run(
        dl,
        finder.id_,
        FindEmbargoRejectTargetNode(out),
        {CASE_ID: case.id_, PROPOSAL_ID: proposal_id},
        EMBARGO_ID.name,
    )

    assert result.status == Status.SUCCESS, result.feedback_message
    found = out[FOUND_EMBARGO_TARGET_KEY]
    assert isinstance(found, FoundEmbargoAnswer)
    assert (
        found.asserted_type
        == MessageSemantics.REJECT_INVITE_TO_EMBARGO_ON_CASE.value
    )
    assert found.invite_id == proposal_id


@pytest.mark.spec("BT-25-009")
def test_an_answer_with_no_open_proposal_is_not_found(
    owner_actor_and_dl: tuple[as_Service, SqliteDataLayer],
) -> None:
    """The trigger's not-found result, with nothing published."""
    owner, dl = owner_actor_and_dl
    finder = _persist_actor(dl, "Finder Co")
    case, _, _ = _build_active_embargo_case(dl, owner.id_, finder.id_)
    out: dict[str, object] = {}

    result, published = _run(
        dl,
        owner.id_,
        FindEmbargoAcceptTargetNode(out),
        {
            CASE_ID: case.id_,
            PROPOSAL_ID: "https://example.org/activities/never-sent",
        },
        EMBARGO_ID.name,
    )

    assert result.status == Status.FAILURE
    assert isinstance(out["error"], VultronNotFoundError)
    assert FOUND_EMBARGO_TARGET_KEY not in out
    assert published is None


# --- Withdraw ------------------------------------------------------------------


@pytest.mark.spec("BT-25-009")
@pytest.mark.spec("EP-09-013")
def test_a_signatory_withdraws_from_the_embargo_in_force(
    finder_actor_and_dl: tuple[as_Service, SqliteDataLayer],
) -> None:
    finder, dl = finder_actor_and_dl
    owner = _persist_actor(dl, "Vendor Co")
    case, _, _ = _build_active_embargo_case(dl, owner.id_, finder.id_)
    participant_id = case.actor_participant_index[finder.id_]
    _agree(dl, participant_id, case)
    out: dict[str, object] = {}

    result, published = _run(
        dl,
        finder.id_,
        FindEmbargoToWithdrawNode(out),
        {CASE_ID: case.id_},
        EMBARGO_ID.name,
    )

    assert result.status == Status.SUCCESS, result.feedback_message
    found = out[FOUND_EMBARGO_TARGET_KEY]
    assert isinstance(found, FoundEmbargoWithdrawal)
    assert found.embargo_id == found.subject_id == case.active_embargo_id
    assert published == case.active_embargo_id


@pytest.mark.spec("BT-25-009")
@pytest.mark.spec("EP-09-013")
def test_the_case_owner_cannot_withdraw(
    owner_actor_and_dl: tuple[as_Service, SqliteDataLayer],
) -> None:
    owner, dl = owner_actor_and_dl
    finder = _persist_actor(dl, "Finder Co")
    case, _, _ = _build_active_embargo_case(dl, owner.id_, finder.id_)
    out: dict[str, object] = {}

    result, published = _run(
        dl,
        owner.id_,
        FindEmbargoToWithdrawNode(out),
        {CASE_ID: case.id_},
        EMBARGO_ID.name,
    )

    assert result.status == Status.FAILURE
    assert isinstance(out["error"], VultronInvalidStateTransitionError)
    assert "case owner" in str(out["error"])
    assert published is None


def _agree(
    dl: SqliteDataLayer, participant_id: str, case: VulnerabilityCase
) -> None:
    assert case.active_embargo_id is not None
    participant = cast(CaseParticipant, dl.read(participant_id))
    participant.embargo_consents = [
        EmbargoConsent(
            embargo_id=case.active_embargo_id,
            state=EmbargoConsentState.AGREED,
        )
    ]
    dl.save(participant)


# --- Terminate -----------------------------------------------------------------


@pytest.mark.spec("BT-25-009")
def test_an_early_termination_is_the_one_requested(
    owner_actor_and_dl: tuple[as_Service, SqliteDataLayer],
) -> None:
    owner, dl = owner_actor_and_dl
    finder = _persist_actor(dl, "Finder Co")
    case, _, _ = _build_active_embargo_case(dl, owner.id_, finder.id_)
    requested = EmbargoTermination.other()
    out: dict[str, object] = {}

    result, published = _run(
        dl,
        owner.id_,
        ChooseTriggerTerminationNode(out),
        {CASE_ID: case.id_, REQUESTED_TERMINATION: requested},
        TERMINATION.name,
    )

    assert result.status == Status.SUCCESS, result.feedback_message
    found = out[FOUND_EMBARGO_TARGET_KEY]
    assert isinstance(found, FoundEmbargoTermination)
    assert found.termination == requested
    assert found.subject_id == case.active_embargo_id
    assert published == requested


@pytest.mark.spec("BT-15-003")
@pytest.mark.spec("EMB-13-003")
def test_a_termination_past_the_end_time_ends_it_at_the_end_time(
    owner_actor_and_dl: tuple[as_Service, SqliteDataLayer],
) -> None:
    """Whatever early cause was asked, the trigger's tree takes the end-time
    path once the end time has passed at the act's instant."""
    owner, dl = owner_actor_and_dl
    finder = _persist_actor(dl, "Finder Co")
    case, _, _ = _build_active_embargo_case(dl, owner.id_, finder.id_)
    end_time = _end_time(dl, case)
    out: dict[str, object] = {}

    result, published = _run(
        dl,
        owner.id_,
        ChooseTriggerTerminationNode(out),
        {
            CASE_ID: case.id_,
            REQUESTED_TERMINATION: EmbargoTermination.other(),
        },
        TERMINATION.name,
        at=end_time + timedelta(days=1),
    )

    assert result.status == Status.SUCCESS, result.feedback_message
    assert isinstance(published, EmbargoTermination)
    assert published.is_end_time_reached


@pytest.mark.spec("BT-25-009")
@pytest.mark.spec("EMB-13-003")
def test_an_end_time_termination_before_the_end_time_is_refused(
    owner_actor_and_dl: tuple[as_Service, SqliteDataLayer],
) -> None:
    owner, dl = owner_actor_and_dl
    finder = _persist_actor(dl, "Finder Co")
    case, _, _ = _build_active_embargo_case(dl, owner.id_, finder.id_)
    assert _end_time(dl, case) > now_utc()
    out: dict[str, object] = {}

    result, published = _run(
        dl,
        owner.id_,
        ChooseTriggerTerminationNode(out),
        {
            CASE_ID: case.id_,
            REQUESTED_TERMINATION: EmbargoTermination.end_time_reached(),
        },
        TERMINATION.name,
    )

    assert result.status == Status.FAILURE
    assert isinstance(out["error"], VultronInvalidStateTransitionError)
    assert published is None


def _end_time(dl: SqliteDataLayer, case: VulnerabilityCase) -> datetime:
    assert case.active_embargo_id is not None
    embargo = dl.read(case.active_embargo_id)
    end_time = getattr(embargo, "end_time", None)
    assert end_time is not None
    return end_time


# --- A stored embargo record the act needs ----------------------------------------


def _forget(dl: SqliteDataLayer, embargo_id: str) -> None:
    assert dl.delete("EmbargoEvent", embargo_id)
    assert dl.read(embargo_id) is None


@pytest.mark.spec("BT-25-009")
def test_an_accept_of_an_embargo_this_store_lacks_is_refused(
    finder_actor_and_dl: tuple[as_Service, SqliteDataLayer],
) -> None:
    """The accept moves that embargo's row, so it needs the record."""
    finder, dl = finder_actor_and_dl
    owner = _persist_actor(dl, "Vendor Co")
    case, proposal_id = _case_with_open_proposal(dl, owner.id_)
    _add_participant(dl, case.id_, finder.id_)
    _forget(dl, case.proposed_embargo_ids[0])
    out: dict[str, object] = {}

    result, published = _run(
        dl,
        finder.id_,
        FindEmbargoAcceptTargetNode(out),
        {CASE_ID: case.id_, PROPOSAL_ID: proposal_id},
        EMBARGO_ID.name,
    )

    assert result.status == Status.FAILURE
    assert isinstance(out["error"], VultronValidationError)
    assert "Could not resolve EmbargoEvent" in str(out["error"])
    assert published is None


@pytest.mark.spec("BT-25-009")
def test_a_reject_needs_no_stored_embargo_record(
    finder_actor_and_dl: tuple[as_Service, SqliteDataLayer],
) -> None:
    """A participant's reject only names the Invite it answers."""
    finder, dl = finder_actor_and_dl
    owner = _persist_actor(dl, "Vendor Co")
    case, proposal_id = _case_with_open_proposal(dl, owner.id_)
    _add_participant(dl, case.id_, finder.id_)
    embargo_id = case.proposed_embargo_ids[0]
    _forget(dl, embargo_id)
    out: dict[str, object] = {}

    result, published = _run(
        dl,
        finder.id_,
        FindEmbargoRejectTargetNode(out),
        {CASE_ID: case.id_, PROPOSAL_ID: proposal_id},
        EMBARGO_ID.name,
    )

    assert result.status == Status.SUCCESS, result.feedback_message
    assert published == embargo_id


def _stored_as_another_type(dl: SqliteDataLayer, object_id: str) -> None:
    _forget(dl, object_id)
    dl.create(make(VultronNote, id_=object_id, content="not an embargo"))


@pytest.mark.spec("BT-25-009")
@pytest.mark.parametrize(
    ("replace", "error"),
    [
        (_forget, VultronNotFoundError),
        (_stored_as_another_type, VultronValidationError),
    ],
)
def test_a_termination_of_an_unstored_embargo_is_refused(
    owner_actor_and_dl: tuple[as_Service, SqliteDataLayer],
    replace: Callable[[SqliteDataLayer, str], None],
    error: type[Exception],
) -> None:
    owner, dl = owner_actor_and_dl
    finder = _persist_actor(dl, "Finder Co")
    case, _, _ = _build_active_embargo_case(dl, owner.id_, finder.id_)
    assert case.active_embargo_id is not None
    replace(dl, case.active_embargo_id)
    out: dict[str, object] = {}

    result, published = _run(
        dl,
        owner.id_,
        ChooseTriggerTerminationNode(out),
        {
            CASE_ID: case.id_,
            REQUESTED_TERMINATION: EmbargoTermination.other(),
        },
        TERMINATION.name,
    )

    assert result.status == Status.FAILURE
    assert isinstance(out["error"], error)
    assert published is None


@pytest.mark.spec("BT-25-009")
@pytest.mark.spec("EP-09-013")
@pytest.mark.parametrize(
    ("replace", "error"),
    [
        (_forget, VultronNotFoundError),
        (_stored_as_another_type, VultronValidationError),
    ],
)
def test_a_withdrawal_from_an_unstored_embargo_is_refused(
    finder_actor_and_dl: tuple[as_Service, SqliteDataLayer],
    replace: Callable[[SqliteDataLayer, str], None],
    error: type[Exception],
) -> None:
    finder, dl = finder_actor_and_dl
    owner = _persist_actor(dl, "Vendor Co")
    case, _, _ = _build_active_embargo_case(dl, owner.id_, finder.id_)
    _agree(dl, case.actor_participant_index[finder.id_], case)
    assert case.active_embargo_id is not None
    replace(dl, case.active_embargo_id)
    out: dict[str, object] = {}

    result, published = _run(
        dl,
        finder.id_,
        FindEmbargoToWithdrawNode(out),
        {CASE_ID: case.id_},
        EMBARGO_ID.name,
    )

    assert result.status == Status.FAILURE
    assert isinstance(out["error"], error)
    assert published is None
