"""Enqueueing goes through ask-check; the report gives yield and misses."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta, timezone
from pathlib import Path

import pytest
from pydantic import ValidationError

from test.metadata.review_queue._records import NOW, answer, item, miss
from vultron.metadata.planning.ask_check import (
    CheckReport,
    Finding,
    FindingReason,
    ItemKind,
    ReaderOutcome,
)
from vultron.metadata.planning.ask_check.models import ReaderName
from vultron.metadata.planning.review_queue import (
    AnswerOutcome,
    DateRange,
    Enqueued,
    ReviewQueueStore,
    SentBack,
    enqueue_checked,
    queue_report,
)


def report(*, blocked: bool = False, error: str | None = None) -> CheckReport:
    findings = (
        (
            Finding(
                reason=FindingReason.JARGON, excerpt="RSH-09", explanation="x"
            ),
        )
        if blocked
        else ()
    )
    return CheckReport(
        kind=ItemKind.ITEM,
        outcomes=(
            ReaderOutcome(reader=ReaderName.COLD_READER, findings=findings),
            ReaderOutcome(reader=ReaderName.PREMISE_CHECKER, error=error),
        ),
    )


class Check:
    def __init__(self, result: CheckReport | Exception) -> None:
        self.result = result
        self.seen: list[tuple[str, ItemKind]] = []

    def __call__(self, text: str, kind: ItemKind) -> CheckReport:
        self.seen.append((text, kind))
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


def test_an_item_is_checked_as_the_maintainer_reads_it(tmp_path: Path) -> None:
    check = Check(report())
    outcome = enqueue_checked(ReviewQueueStore(tmp_path), item(), check)
    assert isinstance(outcome, Enqueued)
    assert outcome.warnings == ()
    assert check.seen == [(item().for_maintainer(), ItemKind.ITEM)]
    assert item().choice in check.seen[0][0]


def test_a_sent_back_item_is_not_stored(tmp_path: Path) -> None:
    store = ReviewQueueStore(tmp_path)
    outcome = enqueue_checked(store, item(), Check(report(blocked=True)))
    assert isinstance(outcome, SentBack)
    assert "RSH-09" in outcome.render()
    assert store.items() == []


def test_a_reader_that_could_not_run_lets_the_item_through(
    tmp_path: Path,
) -> None:
    store = ReviewQueueStore(tmp_path)
    outcome = enqueue_checked(store, item(), Check(report(error="timeout")))
    assert isinstance(outcome, Enqueued)
    assert "timeout" in outcome.warnings[0]
    assert len(store.items()) == 1


def test_a_check_that_crashes_lets_the_item_through(tmp_path: Path) -> None:
    store = ReviewQueueStore(tmp_path)
    outcome = enqueue_checked(store, item(), Check(RuntimeError("boom")))
    assert isinstance(outcome, Enqueued)
    assert "boom" in outcome.warnings[0]
    assert len(store.items()) == 1


def _filled_store(tmp_path: Path) -> ReviewQueueStore:
    store = ReviewQueueStore(tmp_path)
    outcomes = [
        AnswerOutcome.KEPT,
        AnswerOutcome.CHANGED,
        AnswerOutcome.REFRAMED,
        AnswerOutcome.ADDED,
        AnswerOutcome.KEPT,
    ]
    for n, outcome in enumerate(outcomes):
        store.enqueue(item(f"q-{n}"))
        store.answer(answer(f"q-{n}", outcome=outcome))
    store.enqueue(item("q-open"))
    store.enqueue(item("q-old", queued_at=NOW - timedelta(days=30)))
    store.answer(answer("q-old", outcome=AnswerOutcome.CHANGED))
    store.log_miss(miss())
    store.log_miss(miss("m-old", logged_at=NOW - timedelta(days=30)))
    return store


def test_the_report_gives_yield_and_misses_for_a_range(tmp_path: Path) -> None:
    store = _filled_store(tmp_path)
    period = DateRange(since=date(2026, 12, 1), until=date(2026, 12, 14))
    result = queue_report(store.items(), store.misses(), period)
    assert result.queued == 6
    assert result.answered == 5
    assert result.engaged == 3
    assert result.queue_yield == pytest.approx(0.6)
    assert [m.id for m in result.misses] == ["m-1"]
    text = result.render()
    assert "2026-12-01 to 2026-12-14" in text
    assert "Queued: 6 (answered 5, not yet answered 1)" in text
    assert "3 of 5 answered (60%)" in text
    assert "Flipped a spec rule without asking. (PR #7002)" in text


def test_the_latest_answer_is_the_one_counted(tmp_path: Path) -> None:
    store = ReviewQueueStore(tmp_path)
    store.enqueue(item())
    store.answer(answer(outcome=AnswerOutcome.CHANGED))
    store.answer(answer(outcome=AnswerOutcome.KEPT))
    result = queue_report(store.items(), [], DateRange())
    assert result.engaged == 0
    assert result.answered == 1


def test_an_open_range_covers_everything(tmp_path: Path) -> None:
    store = _filled_store(tmp_path)
    result = queue_report(store.items(), store.misses(), DateRange())
    assert result.queued == 7
    assert len(result.misses) == 2
    assert "the start to now" in result.render()


def test_a_report_with_nothing_answered_says_so() -> None:
    result = queue_report([], [], DateRange())
    assert result.queue_yield is None
    assert "Queue yield: no answered items" in result.render()


def test_a_range_that_ends_before_it_starts_is_refused() -> None:
    with pytest.raises(ValidationError, match="ends before it starts"):
        DateRange(since=date(2026, 12, 14), until=date(2026, 12, 1))


_DEC_1_TO_14 = DateRange(since=date(2026, 12, 1), until=date(2026, 12, 14))


@pytest.mark.parametrize(
    ("when", "inside"),
    [
        (datetime(2026, 11, 30, 23, 59, tzinfo=UTC), False),
        (datetime(2026, 12, 1, 0, 0, tzinfo=UTC), True),
        (datetime(2026, 12, 14, 23, 59, tzinfo=UTC), True),
        (datetime(2026, 12, 15, 0, 0, tzinfo=UTC), False),
        # 19:30 at -05:00 on the 14th is already the 15th in UTC.
        (
            datetime(
                2026, 12, 14, 19, 30, tzinfo=timezone(timedelta(hours=-5))
            ),
            False,
        ),
        # 06:00 at +05:00 on the 1st is 01:00 on the 1st in UTC.
        (
            datetime(2026, 12, 1, 6, 0, tzinfo=timezone(timedelta(hours=5))),
            True,
        ),
    ],
)
def test_a_range_holds_both_end_days_in_utc(
    when: datetime, inside: bool
) -> None:
    assert _DEC_1_TO_14.holds(when) is inside


def test_the_report_leaves_out_what_falls_after_the_range(
    tmp_path: Path,
) -> None:
    store = ReviewQueueStore(tmp_path)
    later = NOW + timedelta(days=11)
    store.enqueue(item("q-in"))
    store.enqueue(item("q-late", queued_at=later))
    store.answer(answer("q-late"))
    store.log_miss(miss("m-late", logged_at=later))
    items, misses = store.snapshot()
    result = queue_report(items, misses, _DEC_1_TO_14)
    assert result.queued == 1
    assert result.answered == 0
    assert result.misses == ()
