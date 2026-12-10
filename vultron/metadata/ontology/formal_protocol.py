"""The ontology's formal-protocol layer: the formal protocol's messages,
states and transitions, and the links from what Vultron implements to them.

Every formal term comes from code that holds the formal protocol, never
from a list typed here (ADR-0238):

- The formal message set is :class:`ProtocolShorthand`
  (``formal_protocol/messages.md``).
- The formal RM and EM models are the legacy reference model's transitions,
  ``vultron/bt/report_management/transitions.py`` and
  ``vultron/bt/embargo_management/transitions.py``, which state each move as
  a set of source states and one destination.  A formal RM or EM state is
  named by its single-letter code (SM-01-002).
- The formal CS model is the legacy reference model's 32 states and the
  moves between them, ``vultron/core/case_states/validations.py``
  (ADR-0060).  Each move raises one of the six letters ``vfdpxa``, its
  event.

Terms::

    vultron:formal-message-<shorthand>
    vultron:formal-<RM|EM|CS>-state-<code>
    vultron:formal-<RM|EM|CS>-transition-<source>-<dest>

``vultron:formalCounterpart`` links each term below to its formal
counterparts, derived from the same sources:

- an occasion, to the message of its shorthand (MSM-08);
- a semantic type, to the messages of its occasions' shorthands (the MSM
  mapping, MSM-08-006);
- a state of a machine, to each formal state whose part of that machine's
  type is the state: an RM or EM state is its own formal state, and a VF,
  D or PXA state is the part of each of the formal CS states that contain
  it (ADR-0075);
- a transition, to each formal transition whose source and destination
  parts of that machine's type are the transition's source and
  destination.

A PEC state or transition has no formal counterpart: no formal model
holds the PEC machine's states.  The formal RM and EM models name no
trigger, so an RM or EM transition matches by its source and destination
alone.  This is exact for RM.  For EM, three multi-proposal moves
(``reject`` from PROPOSED to PROPOSED, and ``accept`` and ``reject`` from
REVISE to REVISE) match the formal ``propose`` self-loops, so the report
(:mod:`vultron.metadata.ontology.formal_report`) does not list them.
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

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from enum import Enum, StrEnum
from functools import cache
from types import ModuleType

from rdflib import Graph, Literal, URIRef
from rdflib.namespace import OWL, RDFS

import vultron.bt.embargo_management.transitions as legacy_em
import vultron.bt.report_management.transitions as legacy_rm
from vultron import semantic_registry
from vultron.bt.common import EnumStateTransition
from vultron.core.case_states.validations import (
    is_valid_transition,
    valid_states,
)
from vultron.core.states.cs.parsing import state_string_to_enums
from vultron.core.states.machine_tables import MachineTable, machine_tables
from vultron.errors import TransitionValidationError
from vultron.metadata.msm import entry_shorthands
from vultron.metadata.ontology.layer import (
    GeneratedLayer,
    declare_individual,
    declare_property,
    declare_term,
)
from vultron.metadata.ontology.occasions import occasion_iri
from vultron.metadata.ontology.semantic_types import semantic_type_iri
from vultron.metadata.ontology.state_machines import (
    state_iri,
    transition_iri,
)
from vultron.metadata.ontology.turtle import VULTRON, new_graph
from vultron.semantic_registry._entry import SemanticEntry
from vultron.semantic_registry._occasion import ProtocolShorthand


class FormalModel(StrEnum):
    """The formal protocol's three state models."""

    RM = "RM"
    EM = "EM"
    CS = "CS"


@dataclass(frozen=True)
class FormalState:
    """One state of a formal model.

    Attributes:
        model: The formal model the state belongs to.
        code: The state's code in the formal protocol, such as ``R`` or
            ``Vfdpxa``.
        parts: The core states the formal state is made of: one RM or EM
            state, or a CS state's VF, D and PXA parts.
    """

    model: FormalModel
    code: str
    parts: tuple[Enum, ...]

    @property
    def iri(self) -> URIRef:
        """``vultron:formal-<model>-state-<code>``."""
        return VULTRON[f"formal-{self.model}-state-{self.code}"]

    def part_of(self, state_enum: type[Enum]) -> Enum | None:
        """The part of this state that is a member of *state_enum*, if any."""
        return next((p for p in self.parts if isinstance(p, state_enum)), None)


@dataclass(frozen=True)
class FormalTransition:
    """One move of a formal model.

    Attributes:
        source: The state the move leaves.
        dest: The state the move enters.
        event: The CS event the move raises; ``None`` for RM and EM, whose
            reference model names no trigger.
    """

    source: FormalState
    dest: FormalState
    event: str | None = None

    @property
    def iri(self) -> URIRef:
        """``vultron:formal-<model>-transition-<source>-<dest>``."""
        return VULTRON[
            f"formal-{self.source.model}-transition-{self.source.code}"
            f"-{self.dest.code}"
        ]


def formal_code(state: Enum) -> str:
    """The single-letter code the formal protocol gives an RM or EM state,
    as its enum declares it (SM-01-002), such as ``R`` for ``RM.RECEIVED``.

    Raises:
        ValueError: When the enum declares no single-letter name for
            *state*, or more than one.
    """
    codes = [
        name
        for name, member in type(state).__members__.items()
        if member is state and len(name) == 1
    ]
    if len(codes) != 1:
        raise ValueError(
            f"{state!r} has {len(codes)} single-letter codes {codes}; a formal"
            " RM or EM state has one (SM-01-002)"
        )
    return codes[0]


def _legacy_transitions(
    model: FormalModel, module: ModuleType
) -> tuple[FormalTransition, ...]:
    """Each (source, destination) move the legacy reference *module* states,
    once, in the module's order."""
    pairs = dict.fromkeys(
        (source, row.end_state)
        for row in vars(module).values()
        if isinstance(row, EnumStateTransition)
        for source in row.start_states
    )
    if not pairs:
        raise ValueError(f"{module.__name__} states no {model} transition")

    def state(member: Enum) -> FormalState:
        return FormalState(model, formal_code(member), (member,))

    return tuple(FormalTransition(state(s), state(d)) for s, d in pairs)


def _cs_state(code: str) -> FormalState:
    return FormalState(FormalModel.CS, code, state_string_to_enums(code))


def _cs_event(source: str, dest: str) -> str:
    """The one letter a CS move raises.

    Raises:
        ValueError: When the move changes other than one letter, which a CS
            event does not.
    """
    changed = [d for s, d in zip(source, dest, strict=True) if s != d]
    if len(changed) != 1:
        raise ValueError(
            f"the CS move {source} -> {dest} changes {len(changed)} letters;"
            " a CS event raises one"
        )
    return changed[0]


def _is_cs_move(source: str, dest: str) -> bool:
    try:
        is_valid_transition(source, dest)
    except TransitionValidationError:
        return False
    return True


def _cs_transitions() -> tuple[FormalTransition, ...]:
    states = valid_states()
    return tuple(
        FormalTransition(_cs_state(s), _cs_state(d), _cs_event(s, d))
        for s in states
        for d in states
        if _is_cs_move(s, d)
    )


@cache
def formal_transitions() -> tuple[FormalTransition, ...]:
    """Every move of the formal RM, EM and CS models."""
    return (
        *_legacy_transitions(FormalModel.RM, legacy_rm),
        *_legacy_transitions(FormalModel.EM, legacy_em),
        *_cs_transitions(),
    )


@cache
def formal_states() -> tuple[FormalState, ...]:
    """Every state a formal move leaves or enters, once, in move order."""
    return tuple(
        dict.fromkeys(
            state
            for move in formal_transitions()
            for state in (move.source, move.dest)
        )
    )


def state_counterparts(table: MachineTable, state: Enum) -> list[FormalState]:
    """The formal states whose part of *table*'s type is *state*."""
    return [f for f in formal_states() if f.part_of(table.state_enum) == state]


def transition_counterparts(
    table: MachineTable, source: Enum, dest: Enum
) -> list[FormalTransition]:
    """The formal moves whose parts of *table*'s type go from *source* to
    *dest*."""
    kind = table.state_enum
    return [
        move
        for move in formal_transitions()
        if move.source.part_of(kind) == source
        and move.dest.part_of(kind) == dest
    ]


def formal_message_iri(shorthand: ProtocolShorthand) -> URIRef:
    """``vultron:formal-message-<shorthand>``."""
    return VULTRON[f"formal-message-{shorthand}"]


_CLASSES: dict[str, str] = {
    "FormalMessage": (
        "A message of the formal protocol (formal_protocol/messages.md),"
        " named by its shorthand."
    ),
    "FormalState": "A state of the formal protocol's RM, EM or CS model.",
    "FormalTransition": (
        "A move of the formal protocol's RM, EM or CS model, from a source"
        " state to a destination state."
    ),
}

_OBJECT_PROPERTIES: dict[str, tuple[str | None, str | None, str]] = {
    "formalCounterpart": (
        None,
        None,
        "A formal-protocol term that this implemented occasion, semantic"
        " type, state or transition realizes.",
    ),
    "formalSource": (
        "FormalTransition",
        "FormalState",
        "The formal state the move leaves.",
    ),
    "formalDestination": (
        "FormalTransition",
        "FormalState",
        "The formal state the move enters.",
    ),
}

_DATATYPE_PROPERTIES: dict[str, tuple[str, str]] = {
    "formalModel": (
        "FormalState",
        "The formal model the state belongs to: 'RM', 'EM' or 'CS'.",
    ),
    "formalEvent": (
        "FormalTransition",
        "The CS event a CS move raises: one of V, F, D, P, X and A.",
    ),
}


def _declare_vocabulary(graph: Graph) -> None:
    for name, comment in _CLASSES.items():
        declare_term(graph, name, OWL.Class, comment)
    for name, (domain, range_, comment) in _OBJECT_PROPERTIES.items():
        declare_property(
            graph,
            name,
            OWL.ObjectProperty,
            comment,
            domain=domain,
            range_=range_,
        )
    for name, (domain, comment) in _DATATYPE_PROPERTIES.items():
        declare_property(
            graph, name, OWL.DatatypeProperty, comment, domain=domain
        )


def _add_formal_model(graph: Graph) -> None:
    for shorthand in ProtocolShorthand:
        term = formal_message_iri(shorthand)
        declare_individual(graph, term, "FormalMessage", str(shorthand))
        graph.add((term, RDFS.comment, Literal(shorthand.formal_name)))
    for state in formal_states():
        declare_individual(
            graph, state.iri, "FormalState", f"{state.model} {state.code}"
        )
        graph.add((state.iri, VULTRON.formalModel, Literal(str(state.model))))
    for move in formal_transitions():
        label = f"{move.source.model} {move.source.code} -> {move.dest.code}"
        declare_individual(graph, move.iri, "FormalTransition", label)
        graph.add((move.iri, VULTRON.formalSource, move.source.iri))
        graph.add((move.iri, VULTRON.formalDestination, move.dest.iri))
        if move.event is not None:
            graph.add((move.iri, VULTRON.formalEvent, Literal(move.event)))


def _link(graph: Graph, term: URIRef, counterparts: Sequence[URIRef]) -> None:
    for counterpart in counterparts:
        graph.add((term, VULTRON.formalCounterpart, counterpart))


def _add_message_links(graph: Graph, entries: Sequence[SemanticEntry]) -> None:
    for entry in entries:
        _link(
            graph,
            semantic_type_iri(entry.semantics),
            [formal_message_iri(s) for s in entry_shorthands(entry)],
        )
        for occasion in entry.occasions:
            if occasion.shorthand is not None:
                _link(
                    graph,
                    occasion_iri(occasion),
                    [formal_message_iri(occasion.shorthand)],
                )


def _add_machine_links(graph: Graph, tables: Sequence[MachineTable]) -> None:
    for table in tables:
        for state in table.states:
            _link(
                graph,
                state_iri(table.machine, state),
                [f.iri for f in state_counterparts(table, state)],
            )
        for row in table.transitions:
            _link(
                graph,
                transition_iri(table.machine, row),
                [
                    f.iri
                    for f in transition_counterparts(
                        table, row.source, row.dest
                    )
                ],
            )


def build_formal_protocol_graph(
    registry: Sequence[SemanticEntry] | None = None,
    tables: Sequence[MachineTable] | None = None,
) -> Graph:
    """The formal-protocol layer's triples: the formal terms and the links
    to them.

    Args:
        registry: The entries whose occasions and semantic types to link;
            by default ``SEMANTIC_REGISTRY``.
        tables: The machines whose states and transitions to link; by
            default every machine (:func:`machine_tables`).
    """
    graph = new_graph()
    _declare_vocabulary(graph)
    _add_formal_model(graph)
    _add_message_links(
        graph,
        semantic_registry.SEMANTIC_REGISTRY if registry is None else registry,
    )
    _add_machine_links(graph, machine_tables() if tables is None else tables)
    return graph


LAYER = GeneratedLayer(
    name="formal-protocol",
    title="Vultron formal protocol",
    description=(
        "The formal protocol's messages and its RM, EM and CS states and"
        " transitions, and the link from each implemented occasion, semantic"
        " type, state and transition to its formal counterparts."
    ),
    sources=(
        "vultron/semantic_registry/ (ProtocolShorthand, each occasion's"
        " shorthand)",
        "vultron/metadata/msm/ (entry_shorthands(), the MSM mapping)",
        "vultron/bt/report_management/transitions.py,"
        " vultron/bt/embargo_management/transitions.py (formal RM and EM)",
        "vultron/core/case_states/validations.py (formal CS)",
        "vultron/core/states/machine_tables.py (machine_tables())",
    ),
    build=build_formal_protocol_graph,
)

__all__ = [
    "FormalModel",
    "FormalState",
    "FormalTransition",
    "LAYER",
    "build_formal_protocol_graph",
    "formal_code",
    "formal_message_iri",
    "formal_states",
    "formal_transitions",
    "state_counterparts",
    "transition_counterparts",
]
