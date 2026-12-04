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
writers never interleave. A write that must see the log first (an answer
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
            lines = self.log.read_text(encoding="utf-8").splitlines()
        except FileNotFoundError:
            return []
        except (OSError, UnicodeDecodeError) as exc:
            raise StoreError(
                f"{self.log}: cannot read the log: {exc}"
            ) from exc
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
        line = _RECORD.dump_json(record) + b"\n"
        fd = os.open(self.log, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        try:
            view = memoryview(line)
            while view:
                view = view[os.write(fd, view) :]
            os.fsync(fd)
        finally:
            os.close(fd)

    def records(self) -> list[Record]:
        """Every record, in the order written."""
        with self._locked(fcntl.LOCK_SH):
            return self._read()

    def enqueue(self, item: QueuedItem) -> QueuedItem:
        """Store ``item``; its id must be new to the log."""
        with self._locked(fcntl.LOCK_EX):
            if item.id in _item_ids(self._read()):
                raise StoreError(f"an item {item.id!r} is already queued")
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
        """Record a choice found later that never reached the queue."""
        with self._locked(fcntl.LOCK_EX):
            if miss.id in {r.id for r in self._read() if isinstance(r, Miss)}:
                raise StoreError(f"a miss {miss.id!r} is already logged")
            self._append(miss)
        return miss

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
        answered item is returned: the search serves the past-answer rule
        (decision 8), which applies a recorded reason, not an open question.
        """
        wanted = [t.casefold() for t in terms if t.strip()]
        found: list[ItemView] = []
        for view in self.items():
            if view.answer is None:
                continue
            fields = [view.item.text, view.item.choice, view.item.topic]
            for answer in view.answers:
                fields += [answer.answer, answer.reason or ""]
            haystack = "\n".join(fields).casefold()
            if all(term in haystack for term in wanted):
                found.append(view)
        return found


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
