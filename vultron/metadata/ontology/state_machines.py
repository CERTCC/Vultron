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
"""The state-machine layer: the six protocol machines, as the core runs them.

Each machine (RM, EM, PEC, VF, D and PXA) is a ``vultron:StateMachine``
with its states, its triggers and every row of its transition table, read
through the one transition-table reader,
:func:`vultron.core.states.machine_tables.machine_tables` (ADR-0162,
ADR-0238).  The layer restates no state, trigger or transition: a row added
to a core table is in the layer at the next ``--write``, with no change
here.

Every term this layer mints names its machine, because two machines'
trigger enums can share a value (RM and EM both have ``accept``)::

    vultron:<M>-machine
    vultron:<M>-state-<state>
    vultron:<M>-trigger-<trigger>
    vultron:<M>-transition-<source>-<trigger>-<dest>

``<M>`` is the :class:`~vultron.core.states.machine_tables.ProtocolMachine`
value.  ``<state>`` and ``<trigger>`` are the labels the code serializes
(:func:`enum_label`): a ``StrEnum`` member's value, or a PXA state's member
name (SM-01-001).  Each label is also stated as ``vultron:enumLabel``, so a
reader never parses an IRI.  A label that holds anything but letters,
digits and ``_`` is refused, so ``-`` separates the parts of every IRI
without ambiguity, and every IRI is a Turtle prefixed name.

Some IRIs differ only in letter case, because the code's labels do: the D
machine's ``vultron:D-state-d`` and ``vultron:D-state-D``, and PXA's
``vultron:PXA-state-pXa`` and ``vultron:PXA-state-PXa``.  IRIs are
case-sensitive (RFC 3987), so these are distinct terms; a tool that folds
case cannot hold this layer.

A transition is named by its source, trigger and destination, so two rows
that share a source and a trigger, as the EM table's do (ADR-0130), are two
transitions.  A table that holds one row twice is refused, not merged.
Every refused label and repeated row, in every table, is reported in one
error (EH-07-001).
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Sequence
from enum import Enum, StrEnum

from rdflib import Graph, Literal, URIRef
from rdflib.namespace import OWL, RDF, RDFS

from vultron.core.states.machine_tables import (
    MachineTable,
    MachineTransition,
    ProtocolMachine,
    machine_tables,
)
from vultron.metadata.ontology.layer import GeneratedLayer, declare_term
from vultron.metadata.ontology.turtle import VULTRON, new_graph

#: The classes this layer declares, with their comments.
_CLASSES: dict[str, str] = {
    "StateMachine": (
        "One of the protocol's state machines, as the core's transition"
        " table defines it."
    ),
    "MachineState": "A state of one protocol state machine.",
    "MachineTrigger": (
        "A trigger of one protocol state machine: the name of a move the"
        " machine's transition table allows."
    ),
    "MachineTransition": (
        "One allowed move of a protocol state machine: from a source state,"
        " under a trigger, to a destination state."
    ),
}

#: The object properties this layer declares: ``(domain, range, comment)``
#: by name.
_OBJECT_PROPERTIES: dict[str, tuple[str, str, str]] = {
    "hasState": ("StateMachine", "MachineState", "A state of the machine."),
    "hasTrigger": (
        "StateMachine",
        "MachineTrigger",
        "A trigger of the machine.",
    ),
    "hasTransition": (
        "StateMachine",
        "MachineTransition",
        "A move the machine's transition table allows.",
    ),
    "fromState": (
        "MachineTransition",
        "MachineState",
        "The state the transition leaves.",
    ),
    "onTrigger": (
        "MachineTransition",
        "MachineTrigger",
        "The trigger that makes the transition.",
    ),
    "toState": (
        "MachineTransition",
        "MachineState",
        "The state the transition enters.",
    ),
}

#: The datatype properties this layer declares: ``(comment)`` by name.
_DATATYPE_PROPERTIES: dict[str, str] = {
    "stateScope": (
        "Whose state the machine holds: 'participant', one participant's"
        " own state, or 'case', the case's one shared state (SM-10)."
    ),
    "enumLabel": (
        "The label the core gives a state or trigger: the string the code"
        " serializes it as."
    ),
}

#: A label that may stand in an IRI part: no ``-``, so the parts separate.
_LABEL = re.compile(r"[A-Za-z0-9_]+")


def _label_of(member: Enum) -> str:
    """The label the code serializes *member* as, unchecked."""
    return str(member.value) if isinstance(member, StrEnum) else member.name


def enum_label(member: Enum) -> str:
    """The label the code serializes *member* as.

    A ``StrEnum`` member serializes as its value; a PXA state, whose value
    is a tuple of flags, as its member name (SM-01-001).

    Raises:
        ValueError: When the label holds a character other than a letter,
            a digit or ``_``, which an IRI part of this layer cannot hold.
    """
    label = _label_of(member)
    if not _LABEL.fullmatch(label):
        raise ValueError(_label_problem(member, label))
    return label


def _label_problem(member: Enum, label: str) -> str:
    return (
        f"{member!r} serializes as {label!r}; a state or trigger label in"
        " the state-machine layer holds only letters, digits and '_'"
    )


def machine_iri(machine: ProtocolMachine) -> URIRef:
    """The term of *machine*: ``vultron:<M>-machine``."""
    return VULTRON[f"{machine}-machine"]


def state_iri(machine: ProtocolMachine, state: Enum) -> URIRef:
    """The term of *state* of *machine*: ``vultron:<M>-state-<state>``."""
    return VULTRON[f"{machine}-state-{enum_label(state)}"]


def trigger_iri(machine: ProtocolMachine, trigger: StrEnum) -> URIRef:
    """The term of *trigger* of *machine*: ``vultron:<M>-trigger-<trigger>``."""
    return VULTRON[f"{machine}-trigger-{enum_label(trigger)}"]


def transition_iri(machine: ProtocolMachine, row: MachineTransition) -> URIRef:
    """The term of one row of *machine*'s table:
    ``vultron:<M>-transition-<source>-<trigger>-<dest>``."""
    return VULTRON[
        f"{machine}-transition-{enum_label(row.source)}"
        f"-{enum_label(row.trigger)}-{enum_label(row.dest)}"
    ]


def _declare_vocabulary(graph: Graph) -> None:
    """The classes and properties the layer's statements use."""
    for name, comment in _CLASSES.items():
        declare_term(graph, name, OWL.Class, comment)
    for name, (domain, range_, comment) in _OBJECT_PROPERTIES.items():
        term = declare_term(graph, name, OWL.ObjectProperty, comment)
        graph.add((term, RDFS.domain, VULTRON[domain]))
        graph.add((term, RDFS.range, VULTRON[range_]))
    for name, comment in _DATATYPE_PROPERTIES.items():
        declare_term(graph, name, OWL.DatatypeProperty, comment)
    graph.add((VULTRON.stateScope, RDFS.domain, VULTRON.StateMachine))


def _individual(graph: Graph, term: URIRef, kind: str, label: str) -> None:
    graph.add((term, RDF.type, OWL.NamedIndividual))
    graph.add((term, RDF.type, VULTRON[kind]))
    graph.add((term, RDFS.label, Literal(label)))


def _add_machine(graph: Graph, table: MachineTable) -> None:
    """Add one machine, its states, its triggers and its transitions.

    The table has passed :func:`_table_problems`.
    """
    machine = table.machine
    term = machine_iri(machine)
    _individual(graph, term, "StateMachine", f"{machine} state machine")
    graph.add(
        (
            term,
            RDFS.comment,
            Literal(
                f"The {machine} machine: states from"
                f" {table.state_enum.__name__}, triggers from"
                f" {table.trigger_enum.__name__}."
            ),
        )
    )
    graph.add((term, VULTRON.stateScope, Literal(str(table.scope))))
    for state in table.states:
        state_term = state_iri(machine, state)
        _individual(
            graph, state_term, "MachineState", f"{machine} {enum_label(state)}"
        )
        graph.add((state_term, VULTRON.enumLabel, Literal(enum_label(state))))
        graph.add((term, VULTRON.hasState, state_term))
    for trigger in table.triggers:
        trigger_term = trigger_iri(machine, trigger)
        _individual(
            graph,
            trigger_term,
            "MachineTrigger",
            f"{machine} {enum_label(trigger)}",
        )
        graph.add(
            (trigger_term, VULTRON.enumLabel, Literal(enum_label(trigger)))
        )
        graph.add((term, VULTRON.hasTrigger, trigger_term))
    for row in table.transitions:
        row_term = transition_iri(machine, row)
        source, trigger, dest = (
            enum_label(row.source),
            enum_label(row.trigger),
            enum_label(row.dest),
        )
        _individual(
            graph,
            row_term,
            "MachineTransition",
            f"{machine} {source} -{trigger}-> {dest}",
        )
        graph.add(
            (row_term, VULTRON.fromState, state_iri(machine, row.source))
        )
        graph.add(
            (row_term, VULTRON.onTrigger, trigger_iri(machine, row.trigger))
        )
        graph.add((row_term, VULTRON.toState, state_iri(machine, row.dest)))
        graph.add((term, VULTRON.hasTransition, row_term))


def _table_problems(table: MachineTable) -> list[str]:
    """Every reason *table* cannot be stated: each state or trigger whose
    label cannot stand in an IRI part, and each row it holds more than once,
    named once however often it repeats."""
    machine = table.machine
    problems = [
        f"{machine}: {_label_problem(member, label)}"
        for member in (*table.states, *table.triggers)
        if not _LABEL.fullmatch(label := _label_of(member))
    ]
    counts = Counter(table.transitions)
    problems.extend(
        f"{machine}: the row {_label_of(row.source)}"
        f" -{_label_of(row.trigger)}-> {_label_of(row.dest)}"
        f" is in the table {count} times"
        for row, count in counts.items()
        if count > 1
    )
    return problems


def build_state_machine_graph(
    tables: Sequence[MachineTable] | None = None,
) -> Graph:
    """The state-machine layer's triples.

    Args:
        tables: The machines to state; by default every machine, read
            through :func:`machine_tables` when called.

    Raises:
        ValueError: When a state or trigger label cannot stand in an IRI
            part (:func:`enum_label`), or a table holds a row more than
            once.  The error lists every such problem in every table.
    """
    tables = machine_tables() if tables is None else tables
    if problems := [p for table in tables for p in _table_problems(table)]:
        raise ValueError(
            "the state-machine layer cannot state these tables: "
            + "; ".join(problems)
        )
    graph = new_graph()
    _declare_vocabulary(graph)
    for table in tables:
        _add_machine(graph, table)
    return graph


LAYER = GeneratedLayer(
    name="state-machines",
    title="Vultron state machines",
    description=(
        "The protocol's six state machines (RM, EM, PEC, VF, D and PXA):"
        " each machine's states, triggers and allowed transitions, as the"
        " core's transition tables define them."
    ),
    sources=(
        "vultron/core/states/machine_tables.py (machine_tables())",
        "vultron/core/states/rm.py, em.py, participant_embargo_consent.py",
        "vultron/core/states/cs/ (the VF, D and PXA tables)",
    ),
    build=build_state_machine_graph,
)

__all__ = [
    "LAYER",
    "build_state_machine_graph",
    "enum_label",
    "machine_iri",
    "state_iri",
    "transition_iri",
    "trigger_iri",
]
