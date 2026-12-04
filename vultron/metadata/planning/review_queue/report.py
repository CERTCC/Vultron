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
"""The two review signals for a date range (#6832 decision 13).

- **Queue yield**: of the items queued in the range that the maintainer has
  answered, the share whose answer changed, reframed or added to the agent's
  choice. An unanswered item is counted apart: it was never reviewed, so it
  says nothing yet about whether the queue is noise.
- **Misses**: consequential choices logged in the range that never reached the
  queue, listed by name.
"""

from __future__ import annotations

from collections import Counter

from pydantic import BaseModel, ConfigDict

from vultron.metadata.planning.review_queue.models import (
    AnswerOutcome,
    DateRange,
    ItemView,
    Miss,
)


class QueueReport(BaseModel):
    """Queue yield and misses over one date range."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    period: DateRange
    queued: int
    outcomes: dict[AnswerOutcome, int]
    misses: tuple[Miss, ...]

    @property
    def answered(self) -> int:
        return sum(self.outcomes.values())

    @property
    def engaged(self) -> int:
        return sum(
            n for outcome, n in self.outcomes.items() if outcome.engaged
        )

    @property
    def queue_yield(self) -> float | None:
        """The engaged share of answered items; ``None`` with none answered."""
        return self.engaged / self.answered if self.answered else None

    def render(self) -> str:
        lines = [f"Review queue, {self.period.describe()}"]
        lines.append(
            f"Queued: {self.queued} (answered {self.answered},"
            f" not yet answered {self.queued - self.answered})"
        )
        if self.queue_yield is None:
            lines.append("Queue yield: no answered items")
        else:
            counts = ", ".join(
                f"{outcome.value} {self.outcomes.get(outcome, 0)}"
                for outcome in AnswerOutcome
            )
            lines.append(
                f"Queue yield: {self.engaged} of {self.answered} answered"
                f" ({self.queue_yield:.0%}); {counts}"
            )
        lines.append(f"Misses: {len(self.misses)}")
        for miss in self.misses:
            pr = f" (PR #{miss.pr})" if miss.pr else ""
            lines.append(
                f"- {miss.logged_at:%Y-%m-%d} [{miss.topic}] {miss.description}{pr}"
            )
        return "\n".join(lines)


def queue_report(
    items: list[ItemView], misses: list[Miss], period: DateRange
) -> QueueReport:
    """The signals for items queued, and misses logged, within ``period``."""
    in_range = [v for v in items if period.holds(v.item.queued_at)]
    outcomes = Counter(v.answer.outcome for v in in_range if v.answer)
    return QueueReport(
        period=period,
        queued=len(in_range),
        outcomes=dict(outcomes),
        misses=tuple(m for m in misses if period.holds(m.logged_at)),
    )
