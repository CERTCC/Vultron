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
"""The ``/report_id`` input every report node reads (BTND-01-008).

A report node reads the report it acts on from the ``/report_id`` key of the
vocabulary, never from its constructor (BTND-01-009).  A trigger tree's
lookup publishes the key from the Offer the request names (BT-25-009), and a
factory that still holds the id seeds it for the node with
:func:`~vultron.core.behaviors.act_key_scope.with_act_keys`.
"""

from typing import Any

from py_trees.ports import PortInformation

from vultron.core.behaviors.act_key_ports import (
    ReadsOptionalPorts,
    act_key_ports,
    act_key_remappings,
    act_value,
)
from vultron.core.behaviors.act_keys import REPORT_ID

__all__ = ["ReportIdInputPortMixin"]


class ReportIdInputPortMixin:
    """Read the report a node acts on from ``/report_id`` (BTND-01-008).

    Adds the ``report_id`` input port to whatever ``INPUT_PORTS`` the class
    ends up with, binds it to ``/report_id``, and reads it into
    :attr:`report_id` when the node initialises.  A node cannot act on no
    report, so an unseeded key is a wiring fault that ``BTBridge`` reports
    as an internal error (BT-25-008).
    """

    # Annotation only: binding a value here would make every class that mixes
    # this in look like it had declared its ports (py_trees' abstract check).
    INPUT_PORTS: dict[str, PortInformation]

    #: The report this node acts on, read when it initialises.
    report_id: str

    def __init_subclass__(cls, **kwargs: Any) -> None:
        # As CaseIdInputPortMixin: add the port to the class's own
        # ``INPUT_PORTS`` before the ports base validates them.
        cls.INPUT_PORTS = {**cls.INPUT_PORTS, **act_key_ports(REPORT_ID)}
        super().__init_subclass__(**kwargs)

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        remappings = dict(super()._domain_port_remappings())  # type: ignore[misc]
        remappings.update(act_key_remappings(REPORT_ID))
        return remappings

    def initialise(self) -> None:
        super().initialise()  # type: ignore[misc]
        node: ReadsOptionalPorts = self  # type: ignore[assignment]
        self.report_id = act_value(node, REPORT_ID, str)
