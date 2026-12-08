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
"""The ``vf``, ``d`` and ``pxa`` spellings a ledger's statuses carry, as flags.

Each spelling is one letter per flag, in a fixed order: lower-case when the
flag is down, upper-case when it is up.  The derivation compares the flags a
status spells with the flags already reached (CEH-04-001, CEH-04-015).
"""

from __future__ import annotations

from vultron.core.states.cs import CS_pxa
from vultron.core.states.cs_invariants import CSEvent

#: One spelling's letters, each with the case-state event raising its flag.
FlagLetters = tuple[tuple[str, CSEvent], ...]

#: The flags a fix-path, deployment or public-state value spells, with the
#: case-state event that raises each flag, in the order they are raised.
VF_FLAGS: FlagLetters = (("v", CSEvent.V), ("f", CSEvent.F))
D_FLAGS: FlagLetters = (("d", CSEvent.D),)
PXA_FLAGS: FlagLetters = (
    ("p", CSEvent.P),
    ("x", CSEvent.X),
    ("a", CSEvent.A),
)


def read_flags(value: str, letters: FlagLetters) -> tuple[bool, ...] | None:
    """Read a ``vf``/``d``/``pxa`` spelling as raised flags, or ``None``.

    Each letter is lower-case when its flag is down and upper-case when it is
    up, in the fixed order of *letters*.
    """
    if len(value) != len(letters):
        return None
    flags: list[bool] = []
    for char, (letter, _) in zip(value, letters, strict=True):
        if char == letter:
            flags.append(False)
        elif char == letter.upper():
            flags.append(True)
        else:
            return None
    return tuple(flags)


def spelled(flags: tuple[bool, ...], letters: FlagLetters) -> str:
    """The ``vf``/``d``/``pxa`` spelling of *flags*: upper-case when up."""
    return "".join(
        letter.upper() if up else letter
        for (letter, _), up in zip(letters, flags, strict=True)
    )


def pxa_of(flags: tuple[bool, ...]) -> CS_pxa:
    """The public state the raised *flags* spell, one per ``p``, ``x``, ``a``."""
    return CS_pxa[spelled(flags, PXA_FLAGS)]
