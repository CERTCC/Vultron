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
Declare each such id as a :class:`LatchedId` attribute on the class: it
holds ``None`` until the node latches a value, refuses a blank, and raises
on a read before then, so an early read is the composing code's fault,
raised as one.  Older nodes still write the same check by hand, a property
over :func:`require_latched` and :func:`reject_blank_id`; new code uses
:class:`LatchedId`.
"""

from typing import Protocol, Self, overload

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


class _Named(Protocol):
    """A node: anything with a ``name`` for the error message."""

    name: str


class LatchedId:
    """An id attribute a node is given at construction or latches at tick time.

    Declare it on the class with its annotation
    (``case_id: LatchedId = LatchedId()``): without one, pyright widens the
    attribute to whatever ``__init__`` assigns.  Assigning ``None``
    means "not latched yet"; assigning a blank raises (:func:`reject_blank_id`).
    Reading it before an id is assigned raises (:func:`require_latched`).
    The value is kept on the instance as ``_latched_<name>``.
    """

    def __set_name__(self, owner: type, name: str) -> None:
        self._what = name
        self._slot = f"_latched_{name}"

    @overload
    def __get__(self, obj: None, objtype: type | None = None) -> Self: ...

    @overload
    def __get__(self, obj: _Named, objtype: type | None = None) -> str: ...

    def __get__(
        self, obj: _Named | None, objtype: type | None = None
    ) -> Self | str:
        """The latched id.

        Raises:
            VultronWiringError: Read before an id was latched.
        """
        if obj is None:
            return self
        return require_latched(
            obj.name, getattr(obj, self._slot, None), self._what
        )

    def __set__(self, obj: _Named, value: str | None) -> None:
        """Latch *value*, or ``None`` for "not latched yet".

        Raises:
            VultronWiringError: *value* is blank.
        """
        setattr(obj, self._slot, reject_blank_id(obj.name, value, self._what))


__all__ = ["LatchedId", "reject_blank_id", "require_latched"]
