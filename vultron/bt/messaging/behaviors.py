#!/usr/bin/env python
"""
Provides Vultron messaging behaviors.
"""

#  Copyright (c) 2023 Carnegie Mellon University and Contributors.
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
import logging
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from vultron.bt.messaging.message import Message
    from vultron.bt.states import ActorState

logger = logging.getLogger(__name__)


def incoming_message(state: ActorState, msg: Message) -> None:
    logger.debug("")
    logger.debug("INCOMING MESSAGE: %s", msg)
    state.incoming_messages.append(msg)
