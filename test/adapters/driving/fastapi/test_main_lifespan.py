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

"""The served (root) application runs the OutboxMonitor safety-net drain.

``vultron.adapters.driving.fastapi.main:app`` is what uvicorn serves in every
container.  Starlette does not propagate lifespan events to a mounted
sub-application, so the process-level startup ``app_v2``'s lifespan performs
has to happen in the root lifespan too.  A hand-maintained copy of that list
omitted the ``OutboxMonitor``: no container ever ran the OX-09-002 safety-net
poll, and an activity queued in an outbox that no inline drain happened to be
looping over waited for the next inbound activity to that actor — 111 s for an
ownership-transfer Offer in CI run 36643399281 (#3602, ADR-0112).  The root
lifespan now shares ``_make_lifespan`` with ``app_v2``, so the two cannot
drift apart again.
"""

import pytest
from fastapi.testclient import TestClient

from vultron.adapters.driving.fastapi.main import app
from vultron.adapters.driving.fastapi.outbox_monitor import OutboxMonitor


def test_root_lifespan_starts_the_outbox_monitor_and_stops_it_on_shutdown() -> (
    None
):
    with TestClient(app):
        monitor = getattr(app.state, "outbox_monitor", None)
        assert isinstance(monitor, OutboxMonitor), (
            "the served app must run the OutboxMonitor safety-net drain"
            " (OX-09-002); main.py's root lifespan did not start one"
        )
        task = monitor._task
        assert task is not None
        assert not task.done()
    assert getattr(app.state, "outbox_monitor", None) is None


def test_production_lifespan_restores_dispatcher_and_emitter_slots(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Shutdown puts back the dispatcher and emitter that startup replaced.

    Startup installs a process-wide inbox dispatcher and default emitter. Left
    installed, they changed how a later test's inbox answered a post in the
    same process: a refusal instead of the fault its sender expected (#5874).
    """
    from vultron.adapters.driving.fastapi import inbox_handler
    from vultron.adapters.driving.fastapi.app import app_v2
    from vultron.adapters.driving.fastapi.outbox_handler import drain

    dispatcher_before = object()
    monkeypatch.setattr(
        inbox_handler._DISPATCHER_SLOT, "value", dispatcher_before
    )
    monkeypatch.setattr(drain._DEFAULT_EMITTER_SLOT, "value", None)

    with TestClient(app_v2):
        assert inbox_handler._DISPATCHER_SLOT.value is not dispatcher_before
        assert drain._DEFAULT_EMITTER_SLOT.value is not None

    assert inbox_handler._DISPATCHER_SLOT.value is dispatcher_before
    assert drain._DEFAULT_EMITTER_SLOT.value is None
