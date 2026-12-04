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
"""The review queue's store: one append-only log on the shared volume (#6838).

Every slot container on a host mounts ``/home/vscode/.data``
(``start-dev.sh``), so a log there is one queue for all of them. It is kept
off the repository and off GitHub. ``VULTRON_REVIEW_QUEUE_DIR`` names another
directory; tests always pass a temporary one.

The log is JSON Lines, one :data:`~.models.Record` per line, and nothing in it
is ever rewritten: an answer is a new line naming its item. Each write holds
an exclusive :func:`fcntl.flock` on a lock file beside the log, the way
``.agents/skills/shared/run-heavy.py`` shares its slots across containers, and
each read holds a shared one, so a reader never sees half a line and two
writers never interleave. A write that fails is cut back off, and a tail left
by a writer that died mid-line is no record: reads skip it and the next write
cuts it off. A write that must see the log first (an answer
names an item that must exist; a new id must be unused) reads it under the
same exclusive lock.

A line that does not parse is an error naming the file and line: the log is
written only by this module, so a bad line means damage to report, not to
skip.
"""

from __future__ import annotations

import fcntl
import os
import secrets
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from pydantic import TypeAdapter, ValidationError

from vultron.metadata.planning.review_queue.models import (
    Answer,
    ItemView,
    Miss,
    QueuedItem,
    Record,
)

DEFAULT_STORE_DIR = Path("/home/vscode/.data/review-queue")
STORE_DIR_ENV = "VULTRON_REVIEW_QUEUE_DIR"
LOG_FILE = "queue.jsonl"
LOCK_FILE = "queue.lock"
ITEM_PREFIX = "q"
MISS_PREFIX = "m"

_RECORD: TypeAdapter[Record] = TypeAdapter(Record)


class StoreError(RuntimeError):
    """The log cannot be read, or a write names something it does not hold."""


class UnknownItemError(StoreError):
    """No queued item has this id."""


def store_dir() -> Path:
    """The store directory: ``VULTRON_REVIEW_QUEUE_DIR``, else the shared volume."""
    named = os.environ.get(STORE_DIR_ENV)
    return Path(named) if named else DEFAULT_STORE_DIR


def new_id(prefix: str, when: datetime) -> str:
    """A short id that sorts by day: ``q-20261204-3fa9c1``."""
    return f"{prefix}-{when:%Y%m%d}-{secrets.token_hex(3)}"


class ReviewQueueStore:
    """The append-only log of queued items, answers and misses in one directory."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.log = root / LOG_FILE
        self._lock = root / LOCK_FILE

    @contextmanager
    def _locked(self, operation: int) -> Iterator[None]:
        self.root.mkdir(parents=True, exist_ok=True)
        fd = os.open(self._lock, os.O_RDWR | os.O_CREAT, 0o600)
        try:
            fcntl.flock(fd, operation)
            yield
        finally:
            os.close(fd)

    def _read(self) -> list[Record]:
        try:
            text = self.log.read_text(encoding="utf-8")
        except FileNotFoundError:
            return []
        except (OSError, UnicodeDecodeError) as exc:
            raise StoreError(
                f"{self.log}: cannot read the log: {exc}"
            ) from exc
        # A tail with no newline is a write that never finished (its writer
        # died mid-line): no record yet, and the next append cuts it off.
        lines = text.split("\n")[:-1]
        records: list[Record] = []
        for number, line in enumerate(lines, 1):
            if not line.strip():
                continue
            try:
                records.append(_RECORD.validate_json(line))
            except ValidationError as exc:
                raise StoreError(
                    f"{self.log}:{number}: not a review-queue record: {exc}"
                ) from exc
        return records

    def _append(self, record: Record) -> None:
        """Write one line; on failure, leave the log as it was.

        Called under the exclusive lock. A tail left by a writer that died
        mid-line is cut off first, so the new line starts a line of its own.
        """
        line = _RECORD.dump_json(record) + b"\n"
        fd = os.open(self.log, os.O_RDWR | os.O_APPEND | os.O_CREAT, 0o600)
        try:
            size = _whole_lines_size(fd)
            os.ftruncate(fd, size)
            try:
                view = memoryview(line)
                while view:
                    view = view[os.write(fd, view) :]
                os.fsync(fd)
            except BaseException:
                os.ftruncate(fd, size)
                raise
        finally:
            os.close(fd)

    def records(self) -> list[Record]:
        """Every record, in the order written."""
        with self._locked(fcntl.LOCK_SH):
            return self._read()

    def enqueue(self, item: QueuedItem) -> QueuedItem:
        """Store ``item`` and return it as stored.

        An id the log already holds is replaced by a fresh one, so an item
        that has passed its check is never lost to a clash of ids.
        """
        with self._locked(fcntl.LOCK_EX):
            taken = _item_ids(self._read())
            while item.id in taken:
                item = item.model_copy(
                    update={"id": new_id(ITEM_PREFIX, item.queued_at)}
                )
            self._append(item)
        return item

    def answer(self, answer: Answer) -> ItemView:
        """Write the maintainer's answer back to its item; a later one replaces it."""
        with self._locked(fcntl.LOCK_EX):
            records = self._read()
            if answer.item_id not in _item_ids(records):
                raise UnknownItemError(f"no queued item {answer.item_id!r}")
            self._append(answer)
            records.append(answer)
        return _views(records)[answer.item_id]

    def log_miss(self, miss: Miss) -> Miss:
        """Record a choice found later that never reached the queue.

        As with :meth:`enqueue`, a clashing id is replaced by a fresh one.
        """
        with self._locked(fcntl.LOCK_EX):
            taken = {r.id for r in self._read() if isinstance(r, Miss)}
            while miss.id in taken:
                miss = miss.model_copy(
                    update={"id": new_id(MISS_PREFIX, miss.logged_at)}
                )
            self._append(miss)
        return miss

    def snapshot(self) -> tuple[list[ItemView], list[Miss]]:
        """Every item with its answers, and every miss, from one read of the log."""
        records = self.records()
        return list(_views(records).values()), [
            r for r in records if isinstance(r, Miss)
        ]

    def items(self) -> list[ItemView]:
        """Every queued item with its answers, oldest item first."""
        return list(_views(self.records()).values())

    def item(self, item_id: str) -> ItemView:
        """One item and its answers; :class:`UnknownItemError` if none has the id."""
        try:
            return _views(self.records())[item_id]
        except KeyError:
            raise UnknownItemError(f"no queued item {item_id!r}") from None

    def misses(self) -> list[Miss]:
        """Every logged miss, oldest first."""
        return [r for r in self.records() if isinstance(r, Miss)]

    def search(self, terms: list[str]) -> list[ItemView]:
        """Answered items whose text, choice, topic, answer or reason has every term.

        Case is ignored, and each term may match a different field. Only an
        answered item is returned, and only its answer in force is searched:
        the search serves the past-answer rule (decision 8), which applies the
        maintainer's standing reason, not an open question or an answer they
        replaced. At least one non-blank term is required.
        """
        wanted = [t.strip().casefold() for t in terms if t.strip()]
        if not wanted:
            raise StoreError("search needs at least one non-blank term")
        found: list[ItemView] = []
        for view in self.items():
            answer = view.answer
            if answer is None:
                continue
            fields = [
                view.item.text,
                view.item.choice,
                view.item.topic,
                answer.answer,
                answer.reason or "",
            ]
            haystack = "\n".join(fields).casefold()
            if all(term in haystack for term in wanted):
                found.append(view)
        return found


def _whole_lines_size(fd: int) -> int:
    """The length of the log up to and including its last newline."""
    size = os.fstat(fd).st_size
    step = 4096
    end = size
    while end > 0:
        start = max(0, end - step)
        chunk = os.pread(fd, end - start, start)
        newline = chunk.rfind(b"\n")
        if newline >= 0:
            return start + newline + 1
        end = start
    return 0


def _item_ids(records: list[Record]) -> set[str]:
    return {r.id for r in records if isinstance(r, QueuedItem)}


def _views(records: list[Record]) -> dict[str, ItemView]:
    items = {r.id: r for r in records if isinstance(r, QueuedItem)}
    answers: dict[str, list[Answer]] = {item_id: [] for item_id in items}
    for record in records:
        if isinstance(record, Answer):
            if record.item_id not in answers:
                raise StoreError(
                    f"an answer names no queued item: {record.item_id!r}"
                )
            answers[record.item_id].append(record)
    return {
        item_id: ItemView(item=item, answers=tuple(answers[item_id]))
        for item_id, item in items.items()
    }
