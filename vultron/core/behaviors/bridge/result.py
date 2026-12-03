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

"""The result a BT execution returns to its handler."""

from dataclasses import dataclass

from py_trees.common import Status

from vultron.errors import VultronBTInternalError


@dataclass
class BTExecutionResult:
    """Result of BT execution returned to handler.

    ``internal_error`` separates the two things a bare ``FAILURE`` used to
    conflate: a protocol outcome the tree is entitled to report, and a
    programming error that escaped a node. Callers that make a protocol
    decision from a failure — retry, re-buffer, log level — should consult it,
    because retrying a code bug never converges. See CONCERN-3019.

    Read the flag as *"an internal error reached the bridge"*, not *"no bug
    occurred"*. A node catches only the errors that say its condition is
    unmet and lets every other error escape the tree (BTND-09-004,
    ADR-0223), so an escaped error is what sets the flag. Two known gaps:

    - A node site still listed in the ``_NODE_CATCH_BASELINE`` ratchet of
      ``test/architecture/test_no_broad_except_outside_bt_update.py`` catches
      broadly, so a crash it swallows arrives here as an ordinary ``FAILURE``
      (or even ``SUCCESS``) and is never flagged (#3768).
    - A node that runs a sub-tree through its own ``BTBridge`` must pass the
      inner result's flag on with :meth:`raise_if_internal`; one that returns
      only the inner status hides a crash inside the nested subtree from the
      outer result (CONCERN-3019).
    """

    status: Status
    feedback_message: str = ""
    errors: list[str] | None = None
    internal_error: bool = False
    # The tree never ran: this node is not the replication leader. A caller
    # reports that as "not my job", so it must not have to match the message.
    leader_skipped: bool = False

    def raise_if_internal(self, what: str) -> None:
        """Raise when an internal error reached this run's bridge.

        A node that runs a nested tree calls this on the nested result, so
        the outer bridge flags the error too and a received verdict never
        reads it as a refusal (ADR-0095, ADR-0223).

        Args:
            what: Names the nested run in the message, e.g. ``"Node: nested
                ledger commit for case 'c1'"``.

        Raises:
            VultronBTInternalError: ``internal_error`` is set.  The message
                is *what*, then ``failed:`` and this result's feedback.
        """
        if self.internal_error:
            raise VultronBTInternalError(
                f"{what} failed: {self.feedback_message}"
            )
