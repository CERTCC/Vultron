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

"""Read a value of a preview as a projection may use it (ADR-0219).

A withheld value is an absence: a ``Redacted`` marker anywhere in a preview
reads as nothing, as an omitted field does.
"""

from vultron.core.models.redacted import Redacted


def shown(value: object) -> object | None:
    """*value* as the document may use it: ``None`` for a marker."""
    return None if isinstance(value, Redacted) else value


def shown_text(value: object) -> str | None:
    """*value* when it is shown, non-empty text."""
    value = shown(value)
    return value if isinstance(value, str) and value else None


def shown_items(value: object) -> list[object]:
    """The items a shown list holds that are themselves shown objects: an
    item named only by id, or a marker, has nothing to render."""
    value = shown(value)
    if not isinstance(value, list):
        return []
    return [
        item
        for item in value
        if item is not None and not isinstance(item, (Redacted, str))
    ]


__all__ = ["shown", "shown_items", "shown_text"]
