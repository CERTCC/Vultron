#!/usr/bin/env python
"""One reader for the six protocol state machines' transition tables.

Each machine's table is owned by its own module: RM by
:mod:`vultron.core.states.rm`, EM by :mod:`vultron.core.states.em`, PEC by
:mod:`vultron.core.states.participant_embargo_consent`, and the vendor fix
path (VF), the deployer path (D) and the public state (PXA) by
:mod:`vultron.core.states.cs.transitions`.  This module reads each table
through its module's row helper and returns it in one typed shape, so a tool
that projects the machines (a statechart, the ontology's state layer, a test
holding an occasion's declared transition to its table) reads the same rows
and restates none of them (ADR-0162).

It also records each machine's scope (SM-10): RM, VF, D and PEC move one
participant's state (a PEC row belongs to one participant and one embargo),
and EM and PXA move the case's.

Public API
----------
``ProtocolMachine`` — the six machines.
``StateScope`` — whose state a machine holds: a participant's or the case's.
``MachineTrigger`` — the union of the six trigger enums.
``MachineTransition`` — one row: trigger, source state, destination state.
``MachineTable`` — one machine's states, triggers and transitions.
``machine_table(machine)`` — the table of one machine.
``machine_tables()`` — every table, in ``ProtocolMachine`` order.
``machine_of_trigger(trigger)`` — the machine whose enum holds *trigger*.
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

from collections.abc import Iterable
from enum import Enum, StrEnum
from functools import cache
from typing import Protocol

from pydantic import BaseModel, ConfigDict, Field, model_validator

from vultron.core.states.cs.states import CS_d, CS_pxa, CS_vf
from vultron.core.states.cs.transitions import (
    D_Trigger,
    PXA_Trigger,
    VF_Trigger,
    d_transition_rows,
    pxa_transition_rows,
    vf_transition_rows,
)
from vultron.core.states.em import EM, EM_Trigger, em_transition_rows
from vultron.core.states.participant_embargo_consent import (
    EmbargoConsentState,
    PEC_Trigger,
    pec_transition_rows,
)
from vultron.core.states.rm import RM, RM_Trigger, rm_transition_rows

#: A trigger of any of the six machines.
MachineTrigger = (
    RM_Trigger
    | EM_Trigger
    | PEC_Trigger
    | VF_Trigger
    | D_Trigger
    | PXA_Trigger
)


class ProtocolMachine(StrEnum):
    """The protocol's six state machines (ADR-0162)."""

    RM = "RM"
    EM = "EM"
    PEC = "PEC"
    VF = "VF"
    D = "D"
    PXA = "PXA"


class StateScope(StrEnum):
    """Whose state a machine holds (SM-10-001 to SM-10-004).

    PARTICIPANT: one participant's own state, kept in its participant
        record: RM, VF, D, and PEC, whose row belongs to one participant.
    CASE: the case's shared state, one value for every participant: EM and
        PXA.
    """

    PARTICIPANT = "participant"
    CASE = "case"


_FROZEN = ConfigDict(frozen=True, arbitrary_types_allowed=True)


class MachineTransition(BaseModel):
    """One row of a machine's transition table.

    Attributes:
        trigger: The trigger that makes the move.
        source: The state the move leaves.
        dest: The state the move enters.
    """

    model_config = _FROZEN

    trigger: MachineTrigger
    source: Enum
    dest: Enum


class MachineTable(BaseModel):
    """One machine's states, triggers and transitions, as its module holds
    them.

    Construction fails unless every transition's trigger is a member of
    *trigger_enum* and its source and destination are in *states*, so a
    reader built wrong fails at import, not in a projection.

    Attributes:
        machine: The machine.
        scope: Whose state the machine holds (SM-10).
        state_enum: The machine's state enum, e.g. ``RM``.
        trigger_enum: The machine's trigger enum, e.g. ``RM_Trigger``.
        states: Every state, in enum order.
        triggers: Every trigger, in enum order.
        transitions: Every row of the table, in its module's row order.
    """

    model_config = _FROZEN

    machine: ProtocolMachine
    scope: StateScope
    state_enum: type[Enum]
    trigger_enum: type[StrEnum]
    states: tuple[Enum, ...] = Field(min_length=1)
    triggers: tuple[StrEnum, ...] = Field(min_length=1)
    transitions: tuple[MachineTransition, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def _rows_belong_to_the_machine(self) -> MachineTable:
        problems = [
            f"{row.trigger!r}: {row.source!r} -> {row.dest!r}"
            for row in self.transitions
            if not isinstance(row.trigger, self.trigger_enum)
            or row.source not in self.states
            or row.dest not in self.states
        ]
        if problems:
            raise ValueError(
                f"{self.machine} rows outside its trigger or state enum: "
                + "; ".join(problems)
            )
        return self

    def has_trigger(self, trigger: MachineTrigger) -> bool:
        """True when some row of this table moves under *trigger*."""
        return any(row.trigger is trigger for row in self.transitions)


class _TypedRow(Protocol):
    """A ``TransitionBase`` subclass row, typed by its machine's enums."""

    @property
    def trigger(self) -> MachineTrigger: ...

    @property
    def source(self) -> Enum: ...

    @property
    def dest(self) -> Enum: ...


def _rows(rows: Iterable[_TypedRow]) -> tuple[MachineTransition, ...]:
    return tuple(
        MachineTransition(trigger=r.trigger, source=r.source, dest=r.dest)
        for r in rows
    )


def _em_rows() -> tuple[MachineTransition, ...]:
    """:func:`em_transition_rows`, whose values are strings, typed."""
    return tuple(
        MachineTransition(
            trigger=EM_Trigger(r["trigger"]),
            source=EM(r["source"]),
            dest=EM(r["dest"]),
        )
        for r in em_transition_rows()
    )


def _table(
    machine: ProtocolMachine,
    scope: StateScope,
    state_enum: type[Enum],
    trigger_enum: type[StrEnum],
    transitions: tuple[MachineTransition, ...],
) -> MachineTable:
    return MachineTable(
        machine=machine,
        scope=scope,
        state_enum=state_enum,
        trigger_enum=trigger_enum,
        states=tuple(state_enum),
        triggers=tuple(trigger_enum),
        transitions=transitions,
    )


@cache
def machine_tables() -> tuple[MachineTable, ...]:
    """Every machine's table, in :class:`ProtocolMachine` order.

    Read from each machine's module when first called; the tables are
    static configuration, so the result is cached.
    """
    participant, case = StateScope.PARTICIPANT, StateScope.CASE
    return (
        _table(
            ProtocolMachine.RM,
            participant,
            RM,
            RM_Trigger,
            _rows(rm_transition_rows()),
        ),
        _table(
            ProtocolMachine.EM,
            case,
            EM,
            EM_Trigger,
            _em_rows(),
        ),
        _table(
            ProtocolMachine.PEC,
            participant,
            EmbargoConsentState,
            PEC_Trigger,
            _rows(pec_transition_rows()),
        ),
        _table(
            ProtocolMachine.VF,
            participant,
            CS_vf,
            VF_Trigger,
            _rows(vf_transition_rows()),
        ),
        _table(
            ProtocolMachine.D,
            participant,
            CS_d,
            D_Trigger,
            _rows(d_transition_rows()),
        ),
        _table(
            ProtocolMachine.PXA,
            case,
            CS_pxa,
            PXA_Trigger,
            _rows(pxa_transition_rows()),
        ),
    )


def machine_table(machine: ProtocolMachine) -> MachineTable:
    """The table of *machine*."""
    return next(t for t in machine_tables() if t.machine is machine)


def machine_of_trigger(trigger: MachineTrigger) -> ProtocolMachine:
    """The machine whose trigger enum holds *trigger*.

    Raises:
        ValueError: *trigger* is a member of no machine's trigger enum.
    """
    for table in machine_tables():
        if isinstance(trigger, table.trigger_enum):
            return table.machine
    raise ValueError(f"{trigger!r} is a trigger of no protocol machine")


__all__ = [
    "MachineTable",
    "MachineTransition",
    "MachineTrigger",
    "ProtocolMachine",
    "StateScope",
    "machine_of_trigger",
    "machine_table",
    "machine_tables",
]
