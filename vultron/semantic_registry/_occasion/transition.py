"""Declared transitions: the state-machine moves an occasion carries, and
whose state each one moves (ADR-0162, MSM-08-012, MSM-08-013)."""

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

from enum import StrEnum

from pydantic import BaseModel, model_validator

from vultron.core.states.machine_tables import (
    MachineTrigger,
    ProtocolMachine,
    StateScope,
    machine_of_trigger,
    machine_table,
)
from vultron.semantic_registry._occasion.distinguisher import _FROZEN


class WhoseState(StrEnum):
    """Whose state a declared transition moves (MSM-08-013).

    SENDER: the sending participant's own state, e.g. a Vendor's VF when it
        announces a fix ready.
    RECEIVER: the receiving actor's own state, e.g. a report receiver's RM
        when a report is submitted to it.
    CASE: the case's shared state, e.g. its EM when an embargo is proposed.
    """

    SENDER = "sender"
    RECEIVER = "receiver"
    CASE = "case"

    @property
    def scope(self) -> StateScope:
        """The machine scope this side can move: the case's state for
        ``CASE``, a participant's for ``SENDER`` and ``RECEIVER``."""
        if self is WhoseState.CASE:
            return StateScope.CASE
        return StateScope.PARTICIPANT


class DeclaredTransition(BaseModel):
    """One state-machine move an occasion carries.

    Construction fails unless *trigger* moves some row of its machine's core
    transition table (MSM-08-012), and *whose* fits the machine's scope: RM,
    VF, D and PEC move a participant's state, never the case's, and EM and
    PXA move the case's, never a participant's (MSM-08-013, SM-10-003).

    Attributes:
        trigger: The trigger of the machine that moves, e.g.
            ``RM_Trigger.VALIDATE``.  Its enum names the machine.
        whose: Whose state moves: the sender's, the receiver's or the case's.
    """

    model_config = _FROZEN

    trigger: MachineTrigger
    whose: WhoseState

    @property
    def machine(self) -> ProtocolMachine:
        """The machine *trigger* belongs to."""
        return machine_of_trigger(self.trigger)

    @model_validator(mode="after")
    def _trigger_is_in_the_table(self) -> DeclaredTransition:
        table = machine_table(self.machine)
        if not table.has_trigger(self.trigger):
            raise ValueError(
                f"{self.trigger!r} moves no transition in the {table.machine}"
                " table (MSM-08-012)"
            )
        return self

    @model_validator(mode="after")
    def _whose_fits_the_machine_scope(self) -> DeclaredTransition:
        scope = machine_table(self.machine).scope
        if self.whose.scope is not scope:
            raise ValueError(
                f"{self.machine} holds {scope} state, so a {self.trigger!r}"
                f" move cannot be the {self.whose}'s (MSM-08-013, SM-10-003)"
            )
        return self
