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
"""The two ports every received use case and BT-backed trigger is built with.

Each received use case and each ``SvcBTTriggerBase`` subclass takes the
sync port and the wire-render port as required keyword arguments
(HP-01-046, ARCH-10-001, #4187), as the inbox dispatcher and the trigger
dispatcher give them.  A test that builds one by hand passes
``**use_case_ports(dl)``, the real adapters over the store under test, or
names one port itself when the test is about that port (a mock, a spy).
"""

from typing import TypedDict

from vultron.adapters.driven.sync_activity_adapter import SyncActivityAdapter
from vultron.adapters.driven.wire_render.as2 import As2WireRenderAdapter
from vultron.core.ports.case_outbox import CaseOutboxPersistence
from vultron.core.ports.sync_activity import SyncActivityPort
from vultron.core.ports.wire_render import WireRenderPort


class UseCasePorts(TypedDict):
    """The required port keywords of a received use case or BT trigger."""

    sync_port: SyncActivityPort
    wire_render_port: WireRenderPort


def use_case_ports(dl: CaseOutboxPersistence) -> UseCasePorts:
    """The production adapters for both ports, over *dl*.

    ``SyncActivityAdapter`` writes the activities it sends to *dl*'s outbox,
    as the inbox port factory's adapter does; ``As2WireRenderAdapter`` holds
    no state.
    """
    return UseCasePorts(
        sync_port=SyncActivityAdapter(dl),
        wire_render_port=As2WireRenderAdapter(),
    )


__all__ = ["UseCasePorts", "use_case_ports"]
