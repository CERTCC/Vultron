#!/usr/bin/env python
#  Copyright (c) 2023-2025 Carnegie Mellon University and Contributors.
#  - see Contributors.md for a full list of Contributors
#  - see ContributionInstructions.md for information on how you can Contribute to this project
#  Vultron Multiparty Coordinated Vulnerability Disclosure Protocol Prototype is
#  licensed under a MIT (SEI)-style license, please see LICENSE.md distributed
#  with this Software or contact permission@sei.cmu.edu for full terms.
#  Created, in part, with funding and support from the United States Government
#  (see Acknowledgments file). This program may include and/or can make use of
#  certain third party source code, object code, documentation and other files
#  (“Third Party Software”). See LICENSE.md for more details.
#  Carnegie Mellon®, CERT® and CERT Coordination Center® are registered in the
#  U.S. Patent and Trademark Office by Carnegie Mellon University
"""
Provides state management for the Vultron Behavior Tree
"""

from collections import deque
from collections.abc import Callable
from enum import Flag, auto
from pprint import pprint
from typing import Any

from pydantic import BaseModel, Field

from vultron.bt.messaging.message import Message
from vultron.bt.messaging.states import MessageTypes
from vultron.bt.report_management.report_priority_states import (
    ReportPriority,
)
from vultron.bt.roles.enums import CVDRolesFlag
from vultron.core.states.cs import CS
from vultron.core.states.em import EM
from vultron.core.states.rm import RM


class CapabilityFlag(Flag):
    NoCapability = 0
    DiscoverVulnerability = auto()
    ReportToOthers = auto()
    DevelopFix = auto()
    DeployFix = auto()


class ActorState(BaseModel):
    CVD_role: CVDRolesFlag = CVDRolesFlag.NO_ROLE
    others: dict = Field(default_factory=dict)

    q_rm: RM = RM.START
    q_em: EM = EM.NONE
    q_cs: CS = CS.vfdpxa

    q_rm_history: list[RM] = Field(default_factory=list)
    q_em_history: list[EM] = Field(default_factory=list)
    q_cs_history: list[CS] = Field(default_factory=list)

    incoming_messages: deque = Field(default_factory=deque)

    emit_func: Callable | None = None

    msgs_emitted_this_tick: list[Message | MessageTypes] = Field(
        default_factory=list
    )
    msgs_received_this_tick: list[Message | MessageTypes] = Field(
        default_factory=list
    )
    msg_history: list[Message | MessageTypes] = Field(default_factory=list)
    current_message: Message | MessageTypes | None = None

    priority: ReportPriority = ReportPriority.DEFER
    prioritization_count: int = 0

    capabilities: CapabilityFlag = CapabilityFlag.NoCapability

    reporting_effort_budget: int = 200

    add_participant_func: Callable | None = None
    currently_notifying: Any | None = None

    case: Any | None = None

    name: str = "ActorName"


def main() -> None:
    a = ActorState()
    pprint(a.model_dump())


if __name__ == "__main__":
    main()
