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
"""Queue an item only once ``ask-check`` lets it through (#6832 decision 11).

The text the maintainer will read goes through both readers as an ``item``.
A reader's finding sends it back: nothing is stored, and the findings go to
the caller to rewrite from. A check that cannot run lets the item through
with a warning, as every other use of ``ask-check`` does, so a broken check
never stalls an agent.
"""

from __future__ import annotations

from dataclasses import dataclass

from vultron.metadata.planning.ask_check.hooks import Checker
from vultron.metadata.planning.ask_check.models import CheckReport, ItemKind
from vultron.metadata.planning.review_queue.models import QueuedItem
from vultron.metadata.planning.review_queue.store import ReviewQueueStore


@dataclass(frozen=True)
class Enqueued:
    """The item is in the store; ``warnings`` say what the check could not do."""

    item: QueuedItem
    warnings: tuple[str, ...]


@dataclass(frozen=True)
class SentBack:
    """A reader sent the item back; it was not stored."""

    report: CheckReport

    def render(self) -> str:
        return self.report.render_findings()


def enqueue_checked(
    store: ReviewQueueStore, item: QueuedItem, check: Checker
) -> Enqueued | SentBack:
    """Check ``item`` as the maintainer will read it, then store it if it passes."""
    try:
        report = check(item.for_maintainer(), ItemKind.ITEM)
    # The check must never be the reason an item is lost: whatever broke, the
    # item is stored and the failure is reported (#6836 AC-3).
    except Exception as exc:  # noqa: BLE001
        warning = (
            f"ask-check: the check failed and let the item through: {exc!r}"
        )
        return Enqueued(item=store.enqueue(item), warnings=(warning,))
    if report.blocked:
        return SentBack(report=report)
    return Enqueued(item=store.enqueue(item), warnings=report.warnings)
