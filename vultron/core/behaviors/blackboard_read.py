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

"""Read an optional key through a py_trees blackboard ``Client``.

A ``Client`` raises ``KeyError`` for a key it registered that no one has
set, and ``AttributeError`` for one it never registered.  Only the first is
the absence an optional key may have; the second is a wiring bug.  A
``try``/``except KeyError`` around the read cannot tell an unset key from a
``KeyError`` raised anywhere else in the expression, so a node reads an
optional key here, by asking first, and catches nothing (BTND-09-004).
"""

from typing import Any

import py_trees


# The blackboard holds each key's value untyped (py_trees' ``Client.get``
# returns ``Any``); the caller knows its key's type, so only ``Any`` lets it
# use the value as that type.
def value_if_set(client: py_trees.blackboard.Client, key: str) -> Any:  # noqa: ANN401
    """The value *client* reads at *key*, or ``None`` when it is unset.

    Raises:
        AttributeError: *client* has not registered *key* for reading.
    """
    return client.get(key) if client.exists(key) else None


__all__ = ["value_if_set"]
