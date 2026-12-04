"""Builders for review-queue records with fixed, readable defaults."""

from __future__ import annotations

from datetime import UTC, datetime

from vultron.metadata.planning.review_queue.models import (
    Answer,
    AnswerOutcome,
    Miss,
    QueuedItem,
    Stakes,
)

NOW = datetime(2026, 12, 4, 15, 0, tzinfo=UTC)


def item(item_id: str = "q-1", **overrides: object) -> QueuedItem:
    fields: dict[str, object] = {
        "id": item_id,
        "queued_at": NOW,
        "slot": "vultron_inky",
        "skill": "build",
        "topic": "refusal notices",
        "stakes": Stakes.HIGH,
        "holds_pr": False,
        "pr": 7001,
        "text": "Should a participant who left still get a refusal notice?",
        "choice": "Sent the notice to everyone still on the case.",
    }
    return QueuedItem.model_validate({**fields, **overrides})


def answer(item_id: str = "q-1", **overrides: object) -> Answer:
    fields: dict[str, object] = {
        "item_id": item_id,
        "answered_at": NOW,
        "answer": "Send it to them too.",
        "reason": "this is effectively a thread of invites",
        "outcome": AnswerOutcome.CHANGED,
    }
    return Answer.model_validate({**fields, **overrides})


def miss(miss_id: str = "m-1", **overrides: object) -> Miss:
    fields: dict[str, object] = {
        "id": miss_id,
        "logged_at": NOW,
        "slot": "vultron_inky",
        "topic": "spec rules",
        "description": "Flipped a spec rule without asking.",
        "pr": 7002,
    }
    return Miss.model_validate({**fields, **overrides})
