"""Tests for the transitions occasions declare (ADR-0162).

Covers construction-time validation of ``DeclaredTransition`` and the
``Occasion.transitions`` field (MSM-08-012, MSM-08-013), and the
registry-wide facts: every declared trigger moves a row of its machine's core
transition table, every occasion with an RM, EM or CS shorthand other than an
acknowledgment or an error declares a transition, and no declaration moves
state outside its machine's scope (SM-10-003).  The tests read the core
tables through ``vultron.core.states.machine_tables``, not a generated chart.
"""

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

from typing import Any, cast

import pytest
from pydantic import ValidationError

from vultron.core.behaviors.sender_entitlement import AddresseeSide
from vultron.core.states.cs import D_Trigger, PXA_Trigger, VF_Trigger
from vultron.core.states.em import EM_Trigger
from vultron.core.states.machine_tables import (
    MachineTrigger,
    ProtocolMachine,
    StateScope,
    machine_table,
)
from vultron.core.states.participant_embargo_consent import PEC_Trigger
from vultron.core.states.rm import RM_Trigger
from vultron.semantic_registry import SEMANTIC_REGISTRY
from vultron.semantic_registry._occasion import (
    DeclaredTransition,
    Occasion,
    ProtocolShorthand,
    WhoseState,
)

_OCCASIONS = [o for entry in SEMANTIC_REGISTRY for o in entry.occasions]
_DECLARED = [(o, t) for o in _OCCASIONS for t in o.transitions]


def _occasion(**overrides: Any) -> Occasion:
    fields: dict[str, Any] = {
        "when": "a report receiver judges the report valid",
        "anchor": "report-valid",
        "addressee": AddresseeSide.CASE_MANAGER,
        "description": "Designates the report as valid.",
        "example": "validate_report",
        "shorthand": ProtocolShorthand.RV,
    }
    fields.update(overrides)
    return Occasion(**fields)


def _by_anchor(anchor: str) -> Occasion:
    return next(o for o in _OCCASIONS if o.anchor == anchor)


# ---------------------------------------------------------------------------
# Construction (AC-1)
# ---------------------------------------------------------------------------


@pytest.mark.spec("MSM-08-012")
def test_an_occasion_declares_no_transition_by_default() -> None:
    assert _occasion().transitions == ()


@pytest.mark.spec("MSM-08-012")
@pytest.mark.parametrize(
    ("trigger", "whose", "machine"),
    [
        (RM_Trigger.VALIDATE, WhoseState.SENDER, ProtocolMachine.RM),
        (RM_Trigger.RECEIVE, WhoseState.RECEIVER, ProtocolMachine.RM),
        (EM_Trigger.ACCEPT, WhoseState.CASE, ProtocolMachine.EM),
        (PEC_Trigger.AGREE, WhoseState.SENDER, ProtocolMachine.PEC),
        (VF_Trigger.F, WhoseState.SENDER, ProtocolMachine.VF),
        (D_Trigger.D, WhoseState.SENDER, ProtocolMachine.D),
        (PXA_Trigger.P, WhoseState.CASE, ProtocolMachine.PXA),
    ],
)
def test_a_declared_transition_names_its_machine_by_its_trigger(
    trigger: MachineTrigger, whose: WhoseState, machine: ProtocolMachine
) -> None:
    declared = DeclaredTransition(trigger=trigger, whose=whose)

    assert declared.machine is machine
    assert _occasion(transitions=(declared,)).transitions == (declared,)


@pytest.mark.spec("MSM-08-012")
def test_a_shared_trigger_value_keeps_its_own_machine() -> None:
    # RM_Trigger.ACCEPT and EM_Trigger.ACCEPT are both "accept".
    rm = DeclaredTransition(trigger=RM_Trigger.ACCEPT, whose=WhoseState.SENDER)
    em = DeclaredTransition(trigger=EM_Trigger.ACCEPT, whose=WhoseState.CASE)

    assert (rm.machine, em.machine) == (ProtocolMachine.RM, ProtocolMachine.EM)


@pytest.mark.spec("MSM-08-012")
def test_a_trigger_must_be_a_trigger_enum_member_not_a_string() -> None:
    with pytest.raises(ValidationError):
        # The cast states the wrong type on purpose: the refusal under test
        # is the runtime one.
        DeclaredTransition(
            trigger=cast(MachineTrigger, "validate"),
            whose=WhoseState.SENDER,
        )


@pytest.mark.spec("MSM-08-012")
def test_an_occasion_refuses_one_transition_declared_twice() -> None:
    declared = DeclaredTransition(
        trigger=RM_Trigger.VALIDATE, whose=WhoseState.SENDER
    )

    with pytest.raises(ValidationError, match="declares one transition"):
        _occasion(transitions=(declared, declared))


@pytest.mark.spec("MSM-08-013")
@pytest.mark.spec("SM-10-003")
@pytest.mark.parametrize(
    "trigger",
    [RM_Trigger.CLOSE, VF_Trigger.V, D_Trigger.D, PEC_Trigger.DECLINE],
)
def test_a_participant_machine_never_moves_the_cases_state(
    trigger: MachineTrigger,
) -> None:
    with pytest.raises(ValidationError, match="participant state"):
        DeclaredTransition(trigger=trigger, whose=WhoseState.CASE)


@pytest.mark.spec("MSM-08-013")
@pytest.mark.parametrize("trigger", [EM_Trigger.PROPOSE, PXA_Trigger.A])
@pytest.mark.parametrize("whose", [WhoseState.SENDER, WhoseState.RECEIVER])
def test_a_case_machine_never_moves_a_participants_state(
    trigger: MachineTrigger, whose: WhoseState
) -> None:
    with pytest.raises(ValidationError, match="case state"):
        DeclaredTransition(trigger=trigger, whose=whose)


def test_whose_state_maps_onto_a_machine_scope() -> None:
    assert {w: w.scope for w in WhoseState} == {
        WhoseState.SENDER: StateScope.PARTICIPANT,
        WhoseState.RECEIVER: StateScope.PARTICIPANT,
        WhoseState.CASE: StateScope.CASE,
    }


def test_acknowledgments_and_errors_are_the_k_and_e_replies() -> None:
    replies = {s for s in ProtocolShorthand if s.is_acknowledgment_or_error}

    assert {s.value for s in replies} == {
        "RK",
        "RE",
        "EK",
        "EE",
        "CK",
        "CE",
        "GK",
        "GE",
    }


# ---------------------------------------------------------------------------
# The registry (AC-2, AC-3, AC-4)
# ---------------------------------------------------------------------------


@pytest.mark.spec("MSM-08-012")
def test_every_declared_trigger_moves_a_row_of_its_core_table() -> None:
    missing = [
        f"{o.anchor}: {t.trigger!r}"
        for o, t in _DECLARED
        if not machine_table(t.machine).has_trigger(t.trigger)
    ]

    assert _DECLARED, "no occasion declares a transition"
    assert missing == []


@pytest.mark.spec("MSM-08-012")
def test_every_rm_em_or_cs_shorthand_occasion_declares_a_transition() -> None:
    carriers = [
        o
        for o in _OCCASIONS
        if o.shorthand is not None
        and o.shorthand.value[0] in ("R", "E", "C")
        and not o.shorthand.is_acknowledgment_or_error
    ]
    undeclared = [o.anchor for o in carriers if not o.transitions]

    assert carriers, "no occasion carries an RM, EM or CS shorthand"
    assert undeclared == []


@pytest.mark.spec("MSM-08-012")
def test_an_acknowledgment_or_error_occasion_declares_no_transition() -> None:
    declaring = [
        o.anchor
        for o in _OCCASIONS
        if o.shorthand is not None
        and o.shorthand.is_acknowledgment_or_error
        and o.transitions
    ]

    assert declaring == []


@pytest.mark.spec("MSM-08-013")
@pytest.mark.spec("SM-10-003")
def test_no_occasion_moves_state_outside_its_machines_scope() -> None:
    participant = {
        ProtocolMachine.RM,
        ProtocolMachine.VF,
        ProtocolMachine.D,
        ProtocolMachine.PEC,
    }
    wrong = [
        f"{o.anchor}: {t.machine} {t.trigger} for the {t.whose}"
        for o, t in _DECLARED
        if (t.machine in participant) == (t.whose is WhoseState.CASE)
    ]

    assert wrong == []


@pytest.mark.spec("MSM-08-012")
@pytest.mark.spec("MSM-08-013")
@pytest.mark.parametrize(
    ("anchor", "trigger", "whose"),
    [
        ("report-submission", RM_Trigger.RECEIVE, WhoseState.RECEIVER),
        ("report-valid", RM_Trigger.VALIDATE, WhoseState.SENDER),
        ("embargo-proposal", EM_Trigger.PROPOSE, WhoseState.CASE),
        ("embargo-proposal-acceptance", EM_Trigger.ACCEPT, WhoseState.CASE),
        ("embargo-proposal-acceptance", PEC_Trigger.AGREE, WhoseState.SENDER),
        ("agree-to-embargo-proposal", PEC_Trigger.AGREE, WhoseState.SENDER),
        ("fix-readiness", VF_Trigger.F, WhoseState.SENDER),
        ("participant-public-awareness", PXA_Trigger.P, WhoseState.CASE),
        ("public-awareness", PXA_Trigger.P, WhoseState.CASE),
    ],
)
def test_the_issues_examples_declare_their_transitions(
    anchor: str, trigger: MachineTrigger, whose: WhoseState
) -> None:
    assert DeclaredTransition(trigger=trigger, whose=whose) in (
        _by_anchor(anchor).transitions
    )


@pytest.mark.spec("MSM-08-012")
@pytest.mark.parametrize(
    "anchor",
    [
        "add-note-to-case",
        "add-case-ledger-entry",
        "create-processing-fault",
        "refusal-notice",
        "suggest-actor-to-case",
        "report-acknowledgment",
    ],
)
def test_an_occasion_that_moves_no_machine_declares_none(anchor: str) -> None:
    assert _by_anchor(anchor).transitions == ()
