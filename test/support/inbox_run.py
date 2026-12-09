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
"""Run the production inbox run in a test, with a fake object fetcher.

``FakeFetcher`` stands in for the HTTP object fetch (AKM-05-007), and
``isolate_inbox_run`` keeps what a run queues in the outbox and clears the
process-global per-actor inbox locks.  A test module calls it from an
autouse fixture of its own.
"""

from collections.abc import Iterator
from contextlib import contextmanager

import pytest

from vultron.adapters.driven.http_object_fetch import ObjectFetchResult
from vultron.adapters.driving.fastapi.inbox_orchestration import (
    pipeline as io,
)
from vultron.core.models.object_fetch import ObjectReference


class FakeFetcher:
    """Answers each fetch from a table, recording what it was asked."""

    def __init__(self, answers: dict[str, ObjectFetchResult]) -> None:
        self._answers = answers
        self.asked: list[tuple[ObjectReference, str]] = []

    async def fetch(
        self, reference: ObjectReference, requester_id: str
    ) -> ObjectFetchResult:
        self.asked.append((reference, requester_id))
        return self._answers[reference.object_id]


@contextmanager
def isolate_inbox_run(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Keep anything queued in the outbox, with no HTTP delivery, and clear
    the per-actor inbox locks, for the length of the ``with`` block.

    An ``asyncio.Lock`` binds to its first loop, and a module's tests run
    several.  The outbox patch is undone when the block exits, as the locks
    are cleared, so a block that wraps part of a test leaves the rest of it
    with delivery as it was.
    """

    async def _no_drain(*_args: object, **_kwargs: object) -> None:
        return None

    with monkeypatch.context() as patch:
        patch.setattr(io, "outbox_handler", _no_drain)
        io._actor_inbox_locks.clear()
        try:
            yield
        finally:
            io._actor_inbox_locks.clear()
