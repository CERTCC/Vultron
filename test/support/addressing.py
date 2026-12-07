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
"""Read the recipients an activity names, built or as a JSON body.

AS2 addresses an activity through four fields (``to``, ``cc``, ``bto``,
``bcc``).  Each holds an id, an object with an id, or a list of either.
"""

from collections.abc import Mapping
from typing import cast

#: The four AS2 addressing fields, in the order AS2 lists them.
ADDRESSING_FIELDS = ("to", "cc", "bto", "bcc")


def _field(activity: object, name: str) -> object:
    if isinstance(activity, Mapping):
        return cast(Mapping[str, object], activity).get(name)
    return getattr(activity, name, None)


def _id_of(item: object) -> str:
    if isinstance(item, str):
        return item
    if isinstance(item, Mapping):
        return str(cast(Mapping[str, object], item).get("id"))
    return str(getattr(item, "id_", item))


def addressees(
    activity: object, fields: tuple[str, ...] = ADDRESSING_FIELDS
) -> list[str]:
    """The id of each recipient *activity* names in *fields*, in order.

    *activity* is a built activity or its JSON body; repeats are kept.
    """
    named: list[str] = []
    for name in fields:
        value = _field(activity, name)
        items = (
            cast(list[object], value) if isinstance(value, list) else [value]
        )
        named.extend(_id_of(item) for item in items if item is not None)
    return named
