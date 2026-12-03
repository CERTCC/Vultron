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
"""Inject a store fault: an outbox that cannot take a write.

A node that queues an activity must let a failed outbox write leave the tree
as an internal error, never read it as a refusal (BTND-09-004).  Tests that
pin this break the outbox the same way, so they share this helper.
"""

import pytest

#: The message the broken outbox raises, for a test to find in the result.
OUTBOX_DOWN = "outbox unavailable"


def break_outbox(monkeypatch: pytest.MonkeyPatch, target: object) -> None:
    """Make ``outbox_append`` on *target* raise ``RuntimeError(OUTBOX_DOWN)``.

    *target* is a store instance, or its class when the node reads the store
    through the act's own view of it rather than this instance.  Either way
    the error is a plain ``RuntimeError``: a store fault, not a
    ``VultronError``.
    """

    def _outbox_down(*_args: object) -> bool:
        raise RuntimeError(OUTBOX_DOWN)

    monkeypatch.setattr(target, "outbox_append", _outbox_down)
