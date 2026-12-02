#!/usr/bin/env python
"""Inbox holding: route a delivery as received, and hold it for replay.

The parsed received activity is the one routing and every handler act on,
with its inline objects as its sender sent them (ADR-0224).  Only references
are resolved against the receiver's store
(:func:`~vultron.wire.as2.rehydration.resolve_received_references`), and
nothing from the delivery is written to that store (IO-03-004, DL-06-006): a
case, note or embargo a sender inlines is a claim, and only the handler,
after its guards, writes the core record it gives rise to (CLP-10-038,
CLP-10-039).  A guard that needs the receiver's record reads it by id
(HP-08-006).

An activity deferred until its case is known is held for its replay on the
activity's one
:class:`~vultron.core.models.received_activity_record.ReceivedActivityRecord`
(:meth:`InboxHolding.hold_for_replay`), keyed by the receiver: the received
body the parser sealed, and nothing derived from it, with the record marked
as owing a replay (IO-03-009, ADR-0154).  The replay parses that body again
and routes it as a first delivery is routed
(:meth:`InboxHolding.rehydrate_deferred`).
"""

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

from vultron.adapters.inbox_holding.holding import (
    InboxHolding,
    carry_received_evidence,
)

__all__ = [
    "InboxHolding",
    "carry_received_evidence",
]
