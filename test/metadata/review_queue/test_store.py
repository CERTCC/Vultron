"""The store keeps every record, intact, across writers in separate processes."""

from __future__ import annotations

import json
import multiprocessing
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from pydantic import ValidationError

from test.metadata.review_queue._records import NOW, answer, item, miss
from vultron.metadata.planning.review_queue import (
    AnswerOutcome,
    QueuedItem,
    ReviewQueueStore,
    Stakes,
    StoreError,
    UnknownItemError,
    store_dir,
)
from vultron.metadata.planning.review_queue.models import Answer
from vultron.metadata.planning.review_queue.store import (
    DEFAULT_STORE_DIR,
    STORE_DIR_ENV,
    new_id,
)


def test_store_dir_defaults_to_the_shared_volume(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv(STORE_DIR_ENV)
    assert store_dir() == DEFAULT_STORE_DIR
    assert str(DEFAULT_STORE_DIR).startswith("/home/vscode/.data/")


def test_store_dir_follows_the_environment(tmp_path: Path) -> None:
    # The autouse fixture points it at a temporary directory.
    assert store_dir().is_relative_to(tmp_path)


def test_an_empty_store_holds_nothing(tmp_path: Path) -> None:
    store = ReviewQueueStore(tmp_path / "none")
    assert store.items() == []
    assert store.misses() == []


def test_an_item_is_stored_with_every_field(tmp_path: Path) -> None:
    store = ReviewQueueStore(tmp_path)
    queued = item(holds_pr=True)
    store.enqueue(queued)
    view = store.item("q-1")
    assert view.item == queued
    assert view.answer is None
    stored = json.loads(store.log.read_text(encoding="utf-8"))
    assert stored["record"] == "queued"
    assert set(stored) >= {
        "queued_at",
        "slot",
        "skill",
        "topic",
        "stakes",
        "holds_pr",
        "pr",
        "text",
        "choice",
    }


def test_an_answer_and_its_reason_are_written_back(tmp_path: Path) -> None:
    store = ReviewQueueStore(tmp_path)
    store.enqueue(item())
    view = store.answer(answer())
    assert view.answer == answer()
    assert store.item("q-1").answer == answer()
    stored = store.item("q-1").answer
    assert stored is not None
    assert stored.reason == "this is effectively a thread of invites"


def test_a_later_answer_replaces_the_earlier_one_and_both_stay(
    tmp_path: Path,
) -> None:
    store = ReviewQueueStore(tmp_path)
    store.enqueue(item())
    store.answer(answer(outcome=AnswerOutcome.CHANGED))
    later = answer(
        answered_at=NOW + timedelta(hours=1),
        answer="Keep what you built; that was a misclick.",
        outcome=AnswerOutcome.KEPT,
    )
    view = store.answer(later)
    assert view.answer == later
    assert len(view.answers) == 2


def test_an_answer_to_an_unknown_item_is_refused(tmp_path: Path) -> None:
    store = ReviewQueueStore(tmp_path)
    with pytest.raises(UnknownItemError):
        store.answer(answer("q-missing"))
    assert not store.log.exists()


def test_an_unknown_item_is_reported(tmp_path: Path) -> None:
    with pytest.raises(UnknownItemError):
        ReviewQueueStore(tmp_path).item("q-missing")


def test_a_repeated_id_is_refused(tmp_path: Path) -> None:
    store = ReviewQueueStore(tmp_path)
    store.enqueue(item())
    with pytest.raises(StoreError, match="already queued"):
        store.enqueue(item())
    store.log_miss(miss())
    with pytest.raises(StoreError, match="already logged"):
        store.log_miss(miss())


def test_a_damaged_line_names_the_file_and_line(tmp_path: Path) -> None:
    store = ReviewQueueStore(tmp_path)
    store.enqueue(item())
    with store.log.open("a", encoding="utf-8") as log:
        log.write('{"record": "queued", "id": "q-2"\n')
    with pytest.raises(StoreError, match=r"queue\.jsonl:2:"):
        store.items()


def test_an_answer_with_no_item_in_the_log_is_reported(tmp_path: Path) -> None:
    store = ReviewQueueStore(tmp_path)
    store.root.mkdir(exist_ok=True)
    store.log.write_text(answer().model_dump_json() + "\n", encoding="utf-8")
    with pytest.raises(StoreError, match="names no queued item"):
        store.items()


def test_search_finds_answered_items_by_their_reasons(tmp_path: Path) -> None:
    store = ReviewQueueStore(tmp_path)
    store.enqueue(item("q-1"))
    store.enqueue(item("q-2", text="Which store?", topic="storage"))
    store.enqueue(item("q-3", text="Unanswered thread question"))
    store.answer(answer("q-1"))
    store.answer(answer("q-2", reason=None, answer="Use the volume."))
    assert [v.item.id for v in store.search(["THREAD", "invites"])] == ["q-1"]
    assert [v.item.id for v in store.search(["volume"])] == ["q-2"]
    # An open question is not a past answer.
    assert store.search(["unanswered"]) == []


def test_records_need_a_zoned_time() -> None:
    with pytest.raises(ValidationError, match="time zone"):
        item(queued_at=datetime(2026, 12, 4, 15, 0))  # noqa: DTZ001


@pytest.mark.parametrize(
    "overrides",
    [
        {"text": ""},
        {"choice": " "},
        {"pr": 0},
        {"stakes": "urgent"},
        {"extra": 1},
    ],
)
def test_an_item_validates_at_construction(
    overrides: dict[str, object],
) -> None:
    with pytest.raises(ValidationError):
        QueuedItem.model_validate({**item().model_dump(), **overrides})


def test_an_answer_with_no_reason_is_not_an_empty_reason() -> None:
    assert answer(reason=None).reason is None
    with pytest.raises(ValidationError):
        answer(reason="")


def test_new_ids_sort_by_day() -> None:
    first = new_id("q", datetime(2026, 12, 4, tzinfo=UTC))
    assert first.startswith("q-20261204-")
    assert first != new_id("q", datetime(2026, 12, 4, tzinfo=UTC))


_WRITERS = 4
_PER_WRITER = 20


def _write_and_answer(root: str, writer: int) -> None:
    store = ReviewQueueStore(Path(root))
    for n in range(_PER_WRITER):
        item_id = f"q-{writer}-{n}"
        store.enqueue(
            QueuedItem(
                id=item_id,
                queued_at=NOW,
                slot=f"slot-{writer}",
                skill="build",
                topic="concurrency",
                stakes=Stakes.LOW,
                holds_pr=False,
                pr=None,
                # A long text makes a torn or interleaved write show.
                text=f"item {item_id} " + "x" * 8000,
                choice="kept the default",
            )
        )
        store.answer(
            Answer(
                item_id=item_id,
                answered_at=NOW,
                answer="fine",
                reason=None,
                outcome=AnswerOutcome.KEPT,
            )
        )
        store.log_miss(miss(f"m-{writer}-{n}", slot=f"slot-{writer}"))


def test_concurrent_writers_leave_the_store_intact(tmp_path: Path) -> None:
    # Separate processes stand in for separate containers: both reach the
    # log through the same kernel's file locks on the shared volume.
    context = multiprocessing.get_context("spawn")
    workers = [
        context.Process(target=_write_and_answer, args=(str(tmp_path), w))
        for w in range(_WRITERS)
    ]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join(timeout=120)
    assert [w.exitcode for w in workers] == [0] * _WRITERS
    store = ReviewQueueStore(tmp_path)
    views = store.items()
    total = _WRITERS * _PER_WRITER
    assert len(views) == total
    assert all(len(v.answers) == 1 for v in views)
    assert len(store.misses()) == total
    assert len(store.log.read_text(encoding="utf-8").splitlines()) == 3 * total
