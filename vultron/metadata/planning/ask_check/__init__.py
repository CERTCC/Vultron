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
"""Check what reaches the maintainer for readability and true premises.

Two fresh model calls read every item before the maintainer does (#6832
decision 11, #6836): a **cold reader** given only the item's text, and a
**premise checker** given read-only access to a snapshot of ``origin/main``
(:mod:`~vultron.metadata.planning.ask_check.main_tree`, #6866). Either one's
findings send the item back to the agent; a reader that cannot run lets it
through with a warning. :func:`check_text` is the entry point;
:mod:`~vultron.metadata.planning.ask_check.hooks` wires it to Claude Code.
"""

from vultron.metadata.planning.ask_check.checker import (
    EmptyTextError,
    check_text,
)
from vultron.metadata.planning.ask_check.model_call import (
    MODEL_ALIAS,
    ClaudeCliModelCall,
    ModelAnswer,
    ModelCall,
    ModelCallError,
    ModelRequest,
)
from vultron.metadata.planning.ask_check.models import (
    CheckReport,
    Finding,
    FindingReason,
    ItemKind,
    ReaderOutcome,
)

__all__ = [
    "MODEL_ALIAS",
    "CheckReport",
    "ClaudeCliModelCall",
    "EmptyTextError",
    "Finding",
    "FindingReason",
    "ItemKind",
    "ModelAnswer",
    "ModelCall",
    "ModelCallError",
    "ModelRequest",
    "ReaderOutcome",
    "check_text",
]
