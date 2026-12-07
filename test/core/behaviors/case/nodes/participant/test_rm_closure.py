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

"""``RMClosureWriter`` closes an RM state by ordinary transitions (RMB-14-005).

The writer is the closure path shared by the Leave nodes and the replica
close fan-out.  These tests pin its contract directly, ticking it after a
node that publishes the closing actor's path, as the Leave nodes compose it
(BT-25-001): the path it writes, the no-op at ``RM.CLOSED``, the refusal it
reports when a step is not an RM transition (no override hides it), the
refusal for a status that is not core-shaped, and an internal error in a
step's writer surfacing as the act's internal error.
"""

import py_trees
import pytest
from py_trees.common import Status

from test.core.behaviors.bt_harness import BTTestScenario
from test.support.objects import make
from vultron.core.behaviors.act_keys import CASE_ID, PARTICIPANT_ACTOR_ID
from vultron.core.behaviors.bridge import BTBridge, BTExecutionResult
from vultron.core.behaviors.case.nodes.participant import rm_closure
from vultron.core.behaviors.case.nodes.participant.rm_closure import (
    RMClosurePathNode,
    RMClosureWriter,
)
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.dimensions import RmDimension
from vultron.core.models.participant_status import (
    ParticipantStatus,
    participant_status_rm_state,
)
from vultron.core.states.rm import RM
from vultron.enums.roles import CVDRole
from vultron.errors import VultronValidationError

ACTOR_A = "https://example.test/actors/closure-a"
ACTOR_B = "https://example.test/actors/closure-b"


def _seed_case(
    bt_scenario: BTTestScenario, states: dict[str, RM]
) -> tuple[VulnerabilityCase, dict[str, CaseParticipant]]:
    """Seed a case with one participant per actor, each at its given RM state."""
    case = make(VulnerabilityCase, name="closure case", attributed_to=ACTOR_A)
    participants: dict[str, CaseParticipant] = {}
    for actor_id, rm_state in states.items():
        participant = make(
            CaseParticipant,
            id_=f"{case.id_}/participants/{actor_id.rsplit('/', 1)[-1]}",
            attributed_to=actor_id,
            context=case.id_,
            case_roles=[CVDRole.COORDINATOR],
            participant_statuses=[
                make(
                    ParticipantStatus,
                    rm=RmDimension(state=rm_state),
                    context=case.id_,
                    attributed_to=actor_id,
                )
            ],
        )
        case.add_participant(participant)
        participants[actor_id] = participant
    bt_scenario.seed(*participants.values(), case)
    return case, participants


def _rm_history(bt_scenario: BTTestScenario, participant_id: str) -> list[RM]:
    stored = bt_scenario.dl.read(participant_id)
    assert isinstance(stored, CaseParticipant)
    return [
        participant_status_rm_state(ps) for ps in stored.participant_statuses
    ]


class _PublishPathNode(RMClosurePathNode):
    """Publish the path of the closing actor's record, whatever its state."""

    def update(self) -> Status:
        assert self.datalayer is not None
        case = self.datalayer.read_case(self._case_id)
        assert case is not None
        return self._publish_path(
            case.actor_participant_index[self._closing_actor_id]
        )


def _closure_tree(writer: RMClosureWriter) -> py_trees.behaviour.Behaviour:
    """The path node, then *writer*: the shape a Leave node composes."""
    return py_trees.composites.Sequence(
        name="Closure",
        memory=False,
        children=[_PublishPathNode(name="PublishPath"), writer],
    )


def _close(
    bt_scenario: BTTestScenario,
    tree: py_trees.behaviour.Behaviour,
    case_id: str,
    actor_id: str,
) -> tuple[BTExecutionResult, str]:
    """Run the closure *tree* for *actor_id*, in one act.

    Returns the result and the run's failure reason, ``""`` on success.
    """
    result = bt_scenario.run(
        tree,
        **{CASE_ID.name: case_id, PARTICIPANT_ACTOR_ID.name: actor_id},
    )
    return result, BTBridge.get_failure_reason(tree)


@pytest.mark.spec("RMB-14-005")
@pytest.mark.parametrize(
    ("source", "written"),
    [
        (RM.RECEIVED, [RM.CLOSED]),
        (RM.INVALID, [RM.CLOSED]),
        (RM.ACCEPTED, [RM.CLOSED]),
        (RM.DEFERRED, [RM.CLOSED]),
        (RM.VALID, [RM.DEFERRED, RM.CLOSED]),
        (RM.START, [RM.RECEIVED, RM.CLOSED]),
        (RM.CLOSED, []),
    ],
    ids=lambda v: v.name if isinstance(v, RM) else None,
)
def test_close_writes_the_closure_path(
    bt_scenario: BTTestScenario, source: RM, written: list[RM]
) -> None:
    """One status per step on the path; nothing at all from RM.CLOSED."""
    case, participants = _seed_case(bt_scenario, {ACTOR_A: source})
    participant_id = participants[ACTOR_A].id_
    before = _rm_history(bt_scenario, participant_id)

    result, _ = _close(
        bt_scenario,
        _closure_tree(RMClosureWriter(name="Close", steps_out=[])),
        case.id_,
        ACTOR_A,
    )
    status = result.status

    assert status == Status.SUCCESS
    assert _rm_history(bt_scenario, participant_id) == [*before, *written]


@pytest.mark.spec("CM-23-001")
@pytest.mark.parametrize(
    "source", [RM.VALID, RM.ACCEPTED, RM.CLOSED], ids=lambda s: s.name
)
def test_close_reports_each_step_it_writes(
    bt_scenario: BTTestScenario, source: RM
) -> None:
    """``steps_out`` gets the id of each status written, in path order.

    The CASE_MANAGER commits one ledger entry per reported step, so the list
    must name exactly the new statuses and nothing written before them.
    """
    case, participants = _seed_case(bt_scenario, {ACTOR_A: source})
    participant_id = participants[ACTOR_A].id_
    before = len(_rm_history(bt_scenario, participant_id))
    steps: list[str] = []

    result, _ = _close(
        bt_scenario,
        _closure_tree(RMClosureWriter(name="Close", steps_out=steps)),
        case.id_,
        ACTOR_A,
    )
    status = result.status

    assert status == Status.SUCCESS
    stored = bt_scenario.dl.read(participant_id)
    assert isinstance(stored, CaseParticipant)
    assert steps == [ps.id_ for ps in stored.participant_statuses[before:]]


@pytest.mark.spec("RMB-14-005")
def test_one_writer_closes_each_actor_it_is_given(
    bt_scenario: BTTestScenario,
) -> None:
    """One writer closes whichever actor each ``close`` call names."""
    case, participants = _seed_case(
        bt_scenario, {ACTOR_A: RM.VALID, ACTOR_B: RM.RECEIVED}
    )
    tree = _closure_tree(RMClosureWriter(name="Close", steps_out=[]))

    for actor_id in (ACTOR_A, ACTOR_B):
        result, _ = _close(bt_scenario, tree, case.id_, actor_id)
        status = result.status
        assert status == Status.SUCCESS, actor_id

    assert _rm_history(bt_scenario, participants[ACTOR_A].id_)[-3:] == [
        RM.VALID,
        RM.DEFERRED,
        RM.CLOSED,
    ]
    assert _rm_history(bt_scenario, participants[ACTOR_B].id_)[-2:] == [
        RM.RECEIVED,
        RM.CLOSED,
    ]


@pytest.mark.spec("RMB-14-005")
@pytest.mark.spec("VP-02-004")
def test_a_step_off_the_rm_table_is_refused_not_forced(
    bt_scenario: BTTestScenario, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The writes keep RM adjacency, so ``V → C`` is refused and reported.

    The path is patched to the forbidden single step to show the writer has
    no override to fall back on: the participant stays at RM.VALID.
    """
    case, participants = _seed_case(bt_scenario, {ACTOR_A: RM.VALID})
    participant_id = participants[ACTOR_A].id_
    before = _rm_history(bt_scenario, participant_id)
    monkeypatch.setattr(rm_closure, "rm_closure_path", lambda _s: (RM.CLOSED,))

    result, reason = _close(
        bt_scenario,
        _closure_tree(RMClosureWriter(name="Close", steps_out=[])),
        case.id_,
        ACTOR_A,
    )
    status = result.status

    assert status == Status.FAILURE
    assert "Invalid RM transition <RM.VALID: 'VALID'> → <RM.CLOSED" in reason
    assert f"failed to close RM for actor '{ACTOR_A}'" in reason
    assert _rm_history(bt_scenario, participant_id) == before


@pytest.mark.spec("RMB-14-005")
def test_a_failed_step_keeps_the_rungs_written_and_a_retry_resumes(
    bt_scenario: BTTestScenario, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A refused ``D → C`` leaves the actor at DEFERRED; a retry writes only C.

    Each rung is a legal state on its own, so the writer keeps what it wrote
    rather than rolling back, and the next ``close`` continues the path from
    the state the actor reached instead of re-walking it.
    """
    case, participants = _seed_case(bt_scenario, {ACTOR_A: RM.VALID})
    participant_id = participants[ACTOR_A].id_
    before = _rm_history(bt_scenario, participant_id)
    writer = RMClosureWriter(name="Close", steps_out=[])
    tree = _closure_tree(writer)
    closed_step = writer._writers[RM.CLOSED]

    with monkeypatch.context() as patch:
        patch.setattr(closed_step, "update", lambda: Status.FAILURE)
        result, reason = _close(bt_scenario, tree, case.id_, ACTOR_A)
        status = result.status

    assert status == Status.FAILURE
    assert f"failed to close RM for actor '{ACTOR_A}'" in reason
    assert "at the step to CLOSED" in reason
    assert _rm_history(bt_scenario, participant_id) == [*before, RM.DEFERRED]

    result, _ = _close(bt_scenario, tree, case.id_, ACTOR_A)
    status = result.status

    assert status == Status.SUCCESS
    assert _rm_history(bt_scenario, participant_id) == [
        *before,
        RM.DEFERRED,
        RM.CLOSED,
    ]


@pytest.mark.spec("ARCH-15-001")
def test_unreadable_status_is_reported_as_failure(
    bt_scenario: BTTestScenario, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A status that is not core-shaped fails the closure; nothing is written."""
    case, participants = _seed_case(bt_scenario, {ACTOR_A: RM.ACCEPTED})
    participant_id = participants[ACTOR_A].id_
    before = _rm_history(bt_scenario, participant_id)

    def _raise(*_args: object) -> None:
        raise VultronValidationError("wire-shaped status")

    monkeypatch.setattr(
        rm_closure, "resolve_participant_state_from_dl", _raise
    )

    result, reason = _close(
        bt_scenario,
        _closure_tree(RMClosureWriter(name="Close", steps_out=[])),
        case.id_,
        ACTOR_A,
    )
    status = result.status

    assert status == Status.FAILURE
    assert "not core-shaped" in reason
    assert _rm_history(bt_scenario, participant_id) == before


@pytest.mark.parametrize(
    "item", [RM.ACCEPTED, "CLOSED"], ids=["not-a-closure-rung", "bare-string"]
)
def test_a_path_item_that_names_no_rung_fails_the_closure(
    bt_scenario: BTTestScenario,
    monkeypatch: pytest.MonkeyPatch,
    item: object,
) -> None:
    """An item no arm writes fails the step; it never passes having written
    nothing.  A bare string equal to a rung is such an item: the arms match
    an RM member by identity."""
    case, participants = _seed_case(bt_scenario, {ACTOR_A: RM.ACCEPTED})
    participant_id = participants[ACTOR_A].id_
    before = _rm_history(bt_scenario, participant_id)
    steps: list[str] = []
    monkeypatch.setattr(rm_closure, "rm_closure_path", lambda _s: (item,))

    result, reason = _close(
        bt_scenario,
        _closure_tree(RMClosureWriter(name="Close", steps_out=steps)),
        case.id_,
        ACTOR_A,
    )

    assert result.status == Status.FAILURE
    assert not result.internal_error
    assert repr(item) in reason
    assert "names no closure rung" in reason
    assert steps == []
    assert _rm_history(bt_scenario, participant_id) == before


@pytest.mark.spec("CM-23-001")
def test_a_step_that_reports_no_status_id_fails_the_closure(
    bt_scenario: BTTestScenario, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A write the caller cannot name is a FAILURE, never a silent drop.

    The CASE_MANAGER commits one ledger entry per reported id, so a step
    written without one would be a transition no entry records.
    """
    case, _ = _seed_case(bt_scenario, {ACTOR_A: RM.ACCEPTED})
    steps: list[str] = []
    writer = RMClosureWriter(name="Close", steps_out=steps)
    tree = _closure_tree(writer)
    monkeypatch.setattr(
        writer._writers[RM.CLOSED], "update", lambda: Status.SUCCESS
    )

    result, reason = _close(bt_scenario, tree, case.id_, ACTOR_A)
    status = result.status

    assert status == Status.FAILURE
    assert "reported no status id" in reason
    assert steps == []


@pytest.mark.spec("BT-25-001")
@pytest.mark.parametrize("node_type", ["participant", "case_actor"])
def test_an_internal_error_in_a_step_writer_is_the_acts(
    bt_scenario: BTTestScenario,
    monkeypatch: pytest.MonkeyPatch,
    node_type: str,
) -> None:
    """Each Leave advance writes its steps as children of the act's tree.

    A step writer's crash reaches the run as an internal error, where the
    nested run it replaced reported it as a plain ``FAILURE``.
    """
    from vultron.core.behaviors.case.nodes.leave import (
        AdvanceCaseActorToRMClosedNode,
        AdvanceParticipantToRMClosedNode,
    )
    from vultron.core.behaviors.case.nodes.participant.status import (
        CreateParticipantStatusNode,
    )

    case, participants = _seed_case(bt_scenario, {ACTOR_A: RM.VALID})
    participant_id = participants[ACTOR_A].id_
    before = _rm_history(bt_scenario, participant_id)

    def _broken(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("closure writer broke")

    monkeypatch.setattr(
        CreateParticipantStatusNode, "_persist_status", _broken
    )
    steps: list[str] = []
    node = (
        AdvanceParticipantToRMClosedNode(
            leaving_actor_id=ACTOR_A, case_id=case.id_, closure_steps=steps
        )
        if node_type == "participant"
        else AdvanceCaseActorToRMClosedNode(
            case_actor_id=ACTOR_A, case_id=case.id_, closure_steps=steps
        )
    )

    result = bt_scenario.run(node)

    assert result.internal_error
    bt_scenario.assert_failure(
        result, reason="closure writer broke", allow_internal=True
    )
    assert steps == []
    assert _rm_history(bt_scenario, participant_id) == before


@pytest.mark.spec("RMB-14-005")
@pytest.mark.spec("CM-23-022")
@pytest.mark.parametrize("node_type", ["participant", "case_actor"])
def test_each_leave_advance_writes_and_reports_the_closure_path(
    bt_scenario: BTTestScenario, node_type: str
) -> None:
    """``V → D → C`` from Valid, each step's id reported in order; a second
    tick writes nothing more."""
    from vultron.core.behaviors.case.nodes.leave import (
        AdvanceCaseActorToRMClosedNode,
        AdvanceParticipantToRMClosedNode,
    )

    case, participants = _seed_case(bt_scenario, {ACTOR_A: RM.VALID})
    participant_id = participants[ACTOR_A].id_
    before = _rm_history(bt_scenario, participant_id)
    steps: list[str] = []
    node = (
        AdvanceParticipantToRMClosedNode(
            leaving_actor_id=ACTOR_A, case_id=case.id_, closure_steps=steps
        )
        if node_type == "participant"
        else AdvanceCaseActorToRMClosedNode(
            case_actor_id=ACTOR_A, case_id=case.id_, closure_steps=steps
        )
    )

    bt_scenario.assert_success(bt_scenario.run(node))
    assert _rm_history(bt_scenario, participant_id) == [
        *before,
        RM.DEFERRED,
        RM.CLOSED,
    ]
    stored = bt_scenario.dl.read(participant_id)
    assert isinstance(stored, CaseParticipant)
    assert steps == [ps.id_ for ps in stored.participant_statuses[-2:]]

    bt_scenario.assert_success(bt_scenario.run(node))
    assert steps == []
    assert len(_rm_history(bt_scenario, participant_id)) == len(before) + 2


def _advance(
    node_type: str, actor_id: str, case_id: str, steps: list[str]
) -> py_trees.behaviour.Behaviour:
    from vultron.core.behaviors.case.nodes.leave import (
        AdvanceCaseActorToRMClosedNode,
        AdvanceParticipantToRMClosedNode,
    )

    if node_type == "participant":
        return AdvanceParticipantToRMClosedNode(
            leaving_actor_id=actor_id, case_id=case_id, closure_steps=steps
        )
    return AdvanceCaseActorToRMClosedNode(
        case_actor_id=actor_id, case_id=case_id, closure_steps=steps
    )


@pytest.mark.spec("CM-23-003")
def test_a_leaving_actor_with_no_record_is_skipped(
    bt_scenario: BTTestScenario,
) -> None:
    """The participant path closes nothing for an actor the case never seated."""
    case, participants = _seed_case(bt_scenario, {ACTOR_A: RM.VALID})
    before = _rm_history(bt_scenario, participants[ACTOR_A].id_)
    steps = ["stale"]

    bt_scenario.assert_success(
        bt_scenario.run(_advance("participant", ACTOR_B, case.id_, steps))
    )

    assert steps == []
    assert _rm_history(bt_scenario, participants[ACTOR_A].id_) == before


@pytest.mark.spec("CM-23-002")
def test_a_case_manager_with_no_record_fails_the_closure(
    bt_scenario: BTTestScenario,
) -> None:
    """The CASE_MANAGER path has no absent-actor no-op: it names the actor."""
    case, _ = _seed_case(bt_scenario, {ACTOR_A: RM.VALID})
    steps: list[str] = []
    node = _advance("case_actor", ACTOR_B, case.id_, steps)

    result = bt_scenario.run(node)

    bt_scenario.assert_failure(result)
    bt_scenario.assert_failure_reason(
        node, f"case actor '{ACTOR_B}' not in actor_participant_index"
    )
    assert steps == []


@pytest.mark.parametrize("node_type", ["participant", "case_actor"])
def test_a_missing_participant_record_fails_the_closure(
    bt_scenario: BTTestScenario, node_type: str
) -> None:
    """An index entry whose record is gone is a fault, never a skip."""
    case = make(VulnerabilityCase, name="closure case", attributed_to=ACTOR_A)
    participant = make(
        CaseParticipant,
        id_=f"{case.id_}/participants/gone",
        attributed_to=ACTOR_A,
        context=case.id_,
        case_roles=[CVDRole.COORDINATOR],
    )
    case.add_participant(participant)
    bt_scenario.seed(case)  # the index names a record the store lacks
    participant_id = participant.id_
    steps: list[str] = []
    node = _advance(node_type, ACTOR_A, case.id_, steps)

    result = bt_scenario.run(node)

    bt_scenario.assert_failure(result)
    bt_scenario.assert_failure_reason(
        node, f"participant '{participant_id}' not found or wrong type"
    )
    assert steps == []
