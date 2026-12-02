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

"""``SqliteDataLayer.transaction()``: many calls, one commit (ADR-0146).

Every write inside the block commits together, or none of them does; reads
inside the block see its own writes; a block inside another joins it; and an
outbox enqueue callback fires only once the block has committed.  Run on an
in-memory store (one shared connection, ``StaticPool``) and on a file-backed
one (one connection per ``Session``, ``NullPool``), whose transaction
mechanics differ.
"""

import threading
from typing import Never

import pytest
from sqlalchemy.exc import IntegrityError

from test.support.pool_kind_stores import POOL_KIND_ACTOR, example_note
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.datalayer_sqlite.schema import (
    VultronObjectRecord as DBRecord,
)

pytestmark = pytest.mark.spec("DL-02-004")


class _Boom(Exception):
    """The failure a test block raises part-way."""


def _row(id_: str) -> DBRecord:
    return DBRecord(id_=id_, type_="Note", data={"id": id_, "type": "Note"})


def test_every_write_in_the_block_commits_together(
    dl: SqliteDataLayer,
) -> None:
    first, second = example_note("first"), example_note("second")

    with dl.transaction():
        dl.save(first)
        dl.outbox_append(first.id_)
        dl.save_many([second])

    assert dl.read(first.id_) is not None
    assert dl.read(second.id_) is not None
    assert dl.outbox_list() == [first.id_]


def test_a_block_that_raises_writes_nothing(dl: SqliteDataLayer) -> Never:
    kept = example_note("kept")
    dl.save(kept)
    first, second = example_note("first"), example_note("second")

    # PT012: the body runs in the context manager under test.
    with pytest.raises(_Boom):  # noqa: PT012
        with dl.transaction():
            dl.save(first)
            dl.outbox_append(first.id_)
            dl.save_many([second])
            assert dl.delete(kept.type_, kept.id_)
            raise _Boom

    assert dl.read(first.id_) is None
    assert dl.read(second.id_) is None
    assert dl.read(kept.id_) is not None
    assert dl.outbox_list() == []


def test_reads_inside_the_block_see_its_own_writes(
    dl: SqliteDataLayer,
) -> None:
    note = example_note("seen")

    with dl.transaction():
        dl.save(note)
        assert dl.read(note.id_) is not None
        assert note.id_ in {obj.id_ for obj in dl.list_objects(note.type_)}


def test_another_instance_on_the_same_store_joins_the_block(
    dl: SqliteDataLayer,
) -> Never:
    """Every call on the store from this thread is in the block, not only
    the instance that opened it (a nested tree may clone the store)."""
    note = example_note("clone")

    # PT012: the body runs in the context manager under test.
    with pytest.raises(_Boom):  # noqa: PT012
        with dl.transaction():
            clone = dl.clone_for_actor(POOL_KIND_ACTOR)
            clone.save(note)
            assert dl.read(note.id_) is not None
            raise _Boom

    assert dl.read(note.id_) is None


def test_a_block_inside_another_joins_it(dl: SqliteDataLayer) -> Never:
    inner, outer = example_note("inner"), example_note("outer")

    # PT012: the body runs in the context manager under test.
    with pytest.raises(_Boom):  # noqa: PT012
        with dl.transaction():
            with dl.transaction():
                dl.save(inner)
            dl.save(outer)
            raise _Boom

    assert dl.read(inner.id_) is None
    assert dl.read(outer.id_) is None


def test_a_session_rollback_undoes_only_that_sessions_writes(
    dl: SqliteDataLayer,
) -> None:
    """A CRUD helper's ``rollback()`` inside the block undoes only what its
    own session wrote; the block's other writes stand (SAVEPOINT join)."""
    before, after = example_note("before"), example_note("after")

    with dl.transaction():
        dl.save(before)
        with dl._session() as session:
            session.add(_row("https://example.org/notes/undone"))
            session.flush()
            session.rollback()
        dl.save(after)

    assert dl.read(before.id_) is not None
    assert dl.read(after.id_) is not None
    assert dl.read("https://example.org/notes/undone") is None


def test_a_failed_flush_inside_the_block_does_not_poison_it(
    dl: SqliteDataLayer,
) -> None:
    """A helper whose flush fails (here a duplicate key) and whose error the
    caller handles leaves the block usable, and the block's writes commit."""
    kept = example_note("kept")
    dl.save(kept)
    after = example_note("after-flush")

    with dl.transaction():
        # PT012: the body runs in the context manager under test.
        with pytest.raises(IntegrityError):  # noqa: PT012
            with dl._session() as session:
                session.add(_row(kept.id_))
                session.flush()
        dl.save(after)

    assert dl.read(after.id_) is not None


def test_an_inner_block_that_raises_rolls_back_only_its_own_writes(
    dl: SqliteDataLayer,
) -> Never:
    calls: list[str] = []
    dl.set_enqueue_callback(calls.append)
    outer, inner = example_note("outer-kept"), example_note("inner-undone")

    with dl.transaction():
        dl.save(outer)
        # PT012: the body runs in the context manager under test.
        with pytest.raises(_Boom):  # noqa: PT012
            with dl.transaction():
                dl.save(inner)
                dl.outbox_append(inner.id_)
                raise _Boom

    assert dl.read(outer.id_) is not None
    assert dl.read(inner.id_) is None
    assert dl.outbox_list() == []
    assert calls == [], "the inner block's callback is dropped with it"


def test_a_failing_after_commit_callback_does_not_fail_the_block(
    dl: SqliteDataLayer, caplog: pytest.LogCaptureFixture
) -> None:
    """The block has committed when its callbacks run, so a callback that
    raises is logged and the caller sees the commit succeed."""
    from vultron.adapters.driven.datalayer_sqlite.transaction import (
        run_after_commit,
    )

    note = example_note("committed")

    def _broken() -> None:
        raise RuntimeError("callback broke")

    with dl.transaction():
        dl.save(note)
        run_after_commit(dl._engine, _broken)

    assert dl.read(note.id_) is not None
    assert "after-commit callback" in caplog.text


def test_a_store_opened_on_another_thread_does_not_end_the_block(
    dl: SqliteDataLayer,
) -> Never:
    """Opening the same store on another thread runs its schema check; on
    an in-memory store that waits for the block, so it cannot roll the
    block back by closing the shared connection (#3602)."""
    first, second = example_note("tx-first"), example_note("tx-second")
    errors: list[BaseException] = []

    def _open() -> None:
        try:
            dl.clone_for_actor(POOL_KIND_ACTOR)
        except BaseException as exc:  # noqa: BLE001 — surfaced below
            errors.append(exc)

    # PT012: the body runs in the context manager under test.
    with pytest.raises(_Boom):  # noqa: PT012
        with dl.transaction():
            dl.save(first)
            thread = threading.Thread(target=_open)
            thread.start()
            thread.join(timeout=2)
            dl.save(second)
            raise _Boom
    thread.join(timeout=5)

    assert errors == []
    assert dl.read(first.id_) is None
    assert dl.read(second.id_) is None


def test_the_enqueue_callback_fires_only_after_the_commit(
    dl: SqliteDataLayer,
) -> None:
    calls: list[str] = []
    dl.set_enqueue_callback(calls.append)
    note = example_note("queued")

    with dl.transaction():
        assert dl.outbox_append(note.id_)
        assert calls == []

    assert calls == [POOL_KIND_ACTOR]


def test_a_rolled_back_block_fires_no_enqueue_callback(
    dl: SqliteDataLayer,
) -> Never:
    calls: list[str] = []
    dl.set_enqueue_callback(calls.append)

    # PT012: the body runs in the context manager under test.
    with pytest.raises(_Boom):  # noqa: PT012
        with dl.transaction():
            dl.outbox_append(example_note("dropped").id_)
            raise _Boom

    assert calls == []
    assert dl.outbox_list() == []


def test_another_thread_does_not_see_or_join_an_open_block(
    dl: SqliteDataLayer,
) -> None:
    """A second thread's read neither runs inside the block nor sees its
    uncommitted writes; it sees them once the block commits."""
    note = example_note("threaded")
    seen: list[bool] = []
    errors: list[BaseException] = []

    def reader() -> None:
        try:
            seen.append(dl.read(note.id_) is not None)
        except BaseException as exc:  # noqa: BLE001 — surfaced below
            errors.append(exc)

    with dl.transaction():
        dl.save(note)
        thread = threading.Thread(target=reader)
        thread.start()
        # The in-memory store's reader waits on the session lock until the
        # block ends; a file-backed reader runs now on its own connection.
        thread.join(timeout=2)
    thread.join(timeout=5)

    assert errors == []
    # In memory the reader waited for the commit; on file it read the last
    # committed state, without the block's write.
    assert seen == ([True] if ":memory:" in dl.db_url else [False])
    assert dl.read(note.id_) is not None
