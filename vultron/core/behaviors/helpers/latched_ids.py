#!/usr/bin/env python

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

"""Ids a node is given at construction or latches when it ticks.

A node whose id is known only at tick time is constructed with ``None``,
never a blank placeholder: a blank id compares equal to another blank and
fails later on a field that does not name it (BT-HELPER-01, ARCH-15-002).
The node stores the value as ``str | None`` and reads it through a property
that calls :func:`require_latched`, so a read before the value is latched
is the composing code's fault, raised as one.
"""

from vultron.errors import VultronWiringError


def reject_blank_id(owner: str, value: str | None, what: str) -> str | None:
    """Return *value* unchanged when it names an id or is ``None``.

    Args:
        owner: The node's name, for the error message.
        value: The id given, or ``None`` when the node latches it later.
        what: What the id names, for the error message.

    Raises:
        VultronWiringError: *value* is blank (``""`` or whitespace).
    """
    if value is not None and not value.strip():
        raise VultronWiringError(
            f"{owner}: {what} names an id or is None, never blank"
            f" (BT-HELPER-01), got {value!r}"
        )
    return value


def require_latched(owner: str, value: str | None, what: str) -> str:
    """Return the latched id *value*.

    Args:
        owner: The node's name, for the error message.
        value: The id the node holds; ``None`` when not yet latched.
        what: What the id names, for the error message.

    Raises:
        VultronWiringError: *value* is ``None``: it is read before the node
            latched it, a composition fault, never a refusal of the sender
            (BTND-09-004).
    """
    if value is None:
        raise VultronWiringError(
            f"{owner}: {what} is read before the node latched it"
        )
    return value


__all__ = ["reject_blank_id", "require_latched"]
