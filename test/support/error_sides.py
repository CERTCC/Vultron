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

"""``VultronError`` subclasses that are our own fault, for parametrized tests.

Each is a ``VultronError`` that is not a ``VultronRefusalError``, so a node
that catches only refusals lets it leave the tree, where ``BTBridge`` marks it
internal (BTND-09-004, ADR-0223).  A test that shows a node does not read our
own fault as a refusal parametrizes over these.  Each takes one message.
"""

from vultron.errors import (
    VultronBTInternalError,
    VultronConfigError,
    VultronError,
    VultronOwnStateError,
    VultronProjectionError,
    VultronWiringError,
)

NON_REFUSAL_VULTRON_ERRORS: tuple[type[VultronError], ...] = (
    VultronWiringError,
    VultronBTInternalError,
    VultronConfigError,
    VultronProjectionError,
    VultronOwnStateError,
)

__all__ = ["NON_REFUSAL_VULTRON_ERRORS"]
