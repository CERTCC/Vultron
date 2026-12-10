"""The one transition-table reader for the six protocol machines (ADR-0162).

Each table it returns is its module's table, read through the module's row
helper, with every state and trigger of the machine's enums, and the scope
SM-10 gives the machine.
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

from collections.abc import Callable, Sequence
from enum import Enum, StrEnum
from typing import cast

import pytest
from pydantic import ValidationError

from vultron.core.states.common import TransitionBase
from vultron.core.states.cs import (
    CS_d,
    CS_pxa,
    CS_vf,
    D_Trigger,
    PXA_Trigger,
    VF_Trigger,
    d_transition_rows,
    pxa_transition_rows,
    vf_transition_rows,
)
from vultron.core.states.em import (
    EM,
    EM_TRANSITIONS,
    EM_Trigger,
)
from vultron.core.states.machine_tables import (
    MachineTable,
    MachineTransition,
    MachineTrigger,
    ProtocolMachine,
    StateScope,
    machine_of_trigger,
    machine_table,
    machine_tables,
)
from vultron.core.states.participant_embargo_consent import (
    EmbargoConsentState,
    PEC_Trigger,
    consent_after,
    consent_trigger_is_legal,
)
from vultron.core.states.rm import RM, RM_Trigger, rm_transition_rows

_ENUMS: dict[ProtocolMachine, tuple[type[Enum], type[StrEnum]]] = {
    ProtocolMachine.RM: (RM, RM_Trigger),
    ProtocolMachine.EM: (EM, EM_Trigger),
    ProtocolMachine.PEC: (EmbargoConsentState, PEC_Trigger),
    ProtocolMachine.VF: (CS_vf, VF_Trigger),
    ProtocolMachine.D: (CS_d, D_Trigger),
    ProtocolMachine.PXA: (CS_pxa, PXA_Trigger),
}


def _moves(machine: ProtocolMachine) -> list[tuple[Enum, Enum, Enum]]:
    return [
        (row.trigger, row.source, row.dest)
        for row in machine_table(machine).transitions
    ]


def test_there_is_one_table_per_machine_in_enum_order() -> None:
    assert [t.machine for t in machine_tables()] == list(ProtocolMachine)


@pytest.mark.parametrize("machine", list(ProtocolMachine))
def test_a_table_holds_every_state_and_trigger_of_its_enums(
    machine: ProtocolMachine,
) -> None:
    table = machine_table(machine)
    states, triggers = _ENUMS[machine]

    assert (table.state_enum, table.trigger_enum) == (states, triggers)
    assert table.states == tuple(states)
    assert table.triggers == tuple(triggers)


@pytest.mark.spec("SM-10-001")
@pytest.mark.spec("SM-10-002")
def test_rm_vf_d_and_pec_are_participant_state_em_and_pxa_the_cases() -> None:
    scopes = {t.machine: t.scope for t in machine_tables()}

    assert scopes == {
        ProtocolMachine.RM: StateScope.PARTICIPANT,
        ProtocolMachine.EM: StateScope.CASE,
        ProtocolMachine.PEC: StateScope.PARTICIPANT,
        ProtocolMachine.VF: StateScope.PARTICIPANT,
        ProtocolMachine.D: StateScope.PARTICIPANT,
        ProtocolMachine.PXA: StateScope.CASE,
    }


@pytest.mark.parametrize(
    ("machine", "rows"),
    [
        (ProtocolMachine.RM, rm_transition_rows),
        (ProtocolMachine.VF, vf_transition_rows),
        (ProtocolMachine.D, d_transition_rows),
        (ProtocolMachine.PXA, pxa_transition_rows),
    ],
    ids=["rm", "vf", "d", "pxa"],
)
def test_a_cs_or_rm_table_is_its_modules_rows_in_order(
    machine: ProtocolMachine, rows: Callable[[], Sequence[TransitionBase]]
) -> None:
    assert _moves(machine) == [(r.trigger, r.source, r.dest) for r in rows()]


def test_the_em_table_is_em_transitions() -> None:
    moves = _moves(ProtocolMachine.EM)

    assert len(moves) == len(set(moves))
    assert set(moves) == {
        (trigger, source, dest)
        for trigger, pairs in EM_TRANSITIONS.items()
        for source, dest in pairs
    }


def test_the_pec_table_is_the_consent_table() -> None:
    moves = _moves(ProtocolMachine.PEC)

    assert len(moves) == len(set(moves))
    assert set(moves) == {
        (trigger, state, consent_after(state, trigger))
        for trigger in PEC_Trigger
        for state in EmbargoConsentState
        if consent_trigger_is_legal(state, trigger)
    }


def test_rows_keep_their_machines_enum_types() -> None:
    for table in machine_tables():
        for row in table.transitions:
            assert type(row.trigger) is table.trigger_enum
            assert type(row.source) is table.state_enum
            assert type(row.dest) is table.state_enum


@pytest.mark.parametrize(
    ("trigger", "machine"),
    [
        (RM_Trigger.ACCEPT, ProtocolMachine.RM),
        (EM_Trigger.ACCEPT, ProtocolMachine.EM),
        (PEC_Trigger.AGREE, ProtocolMachine.PEC),
        (VF_Trigger.F, ProtocolMachine.VF),
        (D_Trigger.D, ProtocolMachine.D),
        (PXA_Trigger.X, ProtocolMachine.PXA),
    ],
)
def test_machine_of_trigger_reads_the_triggers_enum(
    trigger: MachineTrigger, machine: ProtocolMachine
) -> None:
    # RM_Trigger.ACCEPT and EM_Trigger.ACCEPT share the value "accept".
    assert machine_of_trigger(trigger) is machine


def test_machine_of_trigger_refuses_a_foreign_enum() -> None:
    class Other(StrEnum):
        ACCEPT = "accept"

    with pytest.raises(ValueError, match="no protocol machine"):
        # The cast states the wrong type on purpose: the refusal under test
        # is the runtime one.
        machine_of_trigger(cast(MachineTrigger, Other.ACCEPT))


def test_has_trigger_is_false_for_a_trigger_with_no_row() -> None:
    table = MachineTable(
        machine=ProtocolMachine.RM,
        scope=StateScope.PARTICIPANT,
        state_enum=RM,
        trigger_enum=RM_Trigger,
        states=tuple(RM),
        triggers=tuple(RM_Trigger),
        transitions=(
            MachineTransition(
                trigger=RM_Trigger.RECEIVE,
                source=RM.START,
                dest=RM.RECEIVED,
            ),
        ),
    )

    assert table.has_trigger(RM_Trigger.RECEIVE)
    assert not table.has_trigger(RM_Trigger.CLOSE)


@pytest.mark.parametrize(
    "row",
    [
        MachineTransition(
            trigger=EM_Trigger.ACCEPT, source=RM.VALID, dest=RM.ACCEPTED
        ),
        MachineTransition(
            trigger=RM_Trigger.ACCEPT, source=EM.PROPOSED, dest=RM.ACCEPTED
        ),
    ],
    ids=["foreign-trigger", "foreign-state"],
)
def test_a_table_refuses_a_row_outside_its_enums(
    row: MachineTransition,
) -> None:
    with pytest.raises(ValidationError, match="outside its trigger or state"):
        MachineTable(
            machine=ProtocolMachine.RM,
            scope=StateScope.PARTICIPANT,
            state_enum=RM,
            trigger_enum=RM_Trigger,
            states=tuple(RM),
            triggers=tuple(RM_Trigger),
            transitions=(row,),
        )
