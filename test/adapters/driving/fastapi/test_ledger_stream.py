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

"""Unit tests for the demo case ledger SSE stream (ADR-0104, #3641)."""

import asyncio
import json
import logging
import signal
import threading
from collections.abc import Callable, Coroutine, Iterator
from types import FrameType
from typing import Any, Never

import pytest

from test.adapters.driving.fastapi.sse_helpers import (
    parse_sse_body,
    read_sse_event,
    save_ledger_entry,
)
from test.support.case_owner import CASE_OWNER_ID
from test.support.objects import make
from vultron.adapters.driven.datalayer_sqlite import (
    SqliteDataLayer,
    reset_datalayer,
)
from vultron.adapters.driving.fastapi.ledger_stream import (
    KEEPALIVE_SECONDS,
    case_ledger_entries,
    format_close_event,
    format_entry_event,
    format_keepalive_comment,
    install_shutdown_signal_hook,
    ledger_entry_payload,
    resolve_resume_index,
    stream_case_ledger,
)
from vultron.core.models.case import VulnerabilityCase
from vultron.shadow.readers.vultron_node import DEFAULT_READ_TIMEOUT
from vultron.wire.as2.vocab.base.objects.actors import as_Service
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCase,
)

POLL = 0.01
ACTOR = "urn:uuid:4d1c0b7e-2f3a-4e5b-8c6d-7e8f9a0b1c2d"


@pytest.fixture
def dl() -> Iterator[SqliteDataLayer]:
    actor = make(as_Service, name="Stream Actor Co")
    reset_datalayer(actor.id_)
    store = SqliteDataLayer("sqlite:///:memory:", actor_id=actor.id_)
    store.clear_all()
    store.create(actor)
    yield store
    store.close()
    reset_datalayer(actor.id_)


@pytest.fixture
def case(dl: SqliteDataLayer) -> as_VulnerabilityCase:
    case_obj = make(
        as_VulnerabilityCase, attributed_to=CASE_OWNER_ID, name="STREAM-CASE"
    )
    dl.create(case_obj)
    return case_obj


def _parse(frame: str) -> dict[str, str]:
    """Parse one SSE frame into its field → value map."""
    assert frame.endswith("\n\n"), frame
    (event,) = parse_sse_body(frame)
    return event


async def _never_disconnected() -> bool:
    return False


async def _collect(
    dl: SqliteDataLayer,
    case_id: str,
    *,
    after_index: int | None = None,
    shutdown: threading.Event | None = None,
    is_disconnected: Callable[
        [], Coroutine[Any, Any, bool]
    ] = _never_disconnected,
    limit: int = 50,
) -> list[str]:
    if shutdown is None:
        shutdown = threading.Event()
        shutdown.set()
    frames: list[str] = []
    async for frame in stream_case_ledger(
        dl,
        case_id,
        actor_id=ACTOR,
        after_index=after_index,
        poll_seconds=POLL,
        is_disconnected=is_disconnected,
        shutdown=shutdown,
    ):
        frames.append(frame)
        assert len(frames) <= limit, "stream did not end"
    return frames


class TestResolveResumeIndex:
    def test_neither_means_replay_everything(self) -> None:
        assert resolve_resume_index(None, None) is None

    def test_since_alone(self) -> None:
        assert resolve_resume_index(3, None) == 3

    def test_last_event_id_alone(self) -> None:
        assert resolve_resume_index(None, "4") == 4

    def test_higher_of_both_wins(self) -> None:
        # A browser reconnect keeps the original ?since= and adds the header.
        assert resolve_resume_index(1, "5") == 5
        assert resolve_resume_index(7, "5") == 7

    def test_surrounding_whitespace_is_tolerated(self) -> None:
        assert resolve_resume_index(None, " 2 ") == 2

    @pytest.mark.parametrize("bad", ["", "abc", "-1", "1.5"])
    def test_non_index_last_event_id_is_refused(self, bad: str) -> None:
        with pytest.raises(ValueError, match="Last-Event-ID"):
            resolve_resume_index(None, bad)


class TestFraming:
    def test_entry_event_carries_index_and_list_payload(
        self, dl: SqliteDataLayer, case: VulnerabilityCase
    ) -> None:
        entry = save_ledger_entry(dl, case.id_, 2)
        fields = _parse(format_entry_event(entry))
        assert fields["id"] == "2"
        assert json.loads(fields["data"]) == ledger_entry_payload(entry)

    def test_payload_is_the_wire_form_without_nones(
        self, dl: SqliteDataLayer, case: VulnerabilityCase
    ) -> None:
        payload = ledger_entry_payload(save_ledger_entry(dl, case.id_, 0))
        assert payload["logIndex"] == 0
        assert "log_index" not in payload
        assert None not in payload.values()

    def test_close_event(self) -> None:
        assert _parse(format_close_event()) == {"event": "close", "data": ""}


class TestCaseLedgerEntries:
    def test_sorted_and_scoped_to_the_case(
        self, dl: SqliteDataLayer, case: VulnerabilityCase
    ) -> None:
        other = make(
            as_VulnerabilityCase, attributed_to=CASE_OWNER_ID, name="OTHER"
        )
        dl.create(other)
        for i in (2, 0, 1):
            save_ledger_entry(dl, case.id_, i)
        save_ledger_entry(dl, other.id_, 0)
        entries = case_ledger_entries(dl, case.id_)
        assert [e.log_index for e in entries] == [0, 1, 2]
        assert {e.context for e in entries} == {case.id_}


class TestStreamCaseLedger:
    def test_replays_stored_entries_then_closes_on_shutdown(
        self, dl: SqliteDataLayer, case: VulnerabilityCase
    ) -> None:
        for i in range(3):
            save_ledger_entry(dl, case.id_, i)
        frames = asyncio.run(_collect(dl, case.id_))
        assert [_parse(f).get("id") for f in frames[:-1]] == ["0", "1", "2"]
        assert frames[-1] == format_close_event()

    def test_after_index_skips_entries_at_or_below_it(
        self, dl: SqliteDataLayer, case: VulnerabilityCase
    ) -> None:
        for i in range(4):
            save_ledger_entry(dl, case.id_, i)
        frames = asyncio.run(_collect(dl, case.id_, after_index=1))
        assert [_parse(f).get("id") for f in frames[:-1]] == ["2", "3"]

    def test_empty_ledger_sends_only_close(
        self, dl: SqliteDataLayer, case: VulnerabilityCase
    ) -> None:
        assert asyncio.run(_collect(dl, case.id_)) == [format_close_event()]

    def test_pushes_an_entry_committed_after_connect(
        self, dl: SqliteDataLayer, case: VulnerabilityCase
    ) -> None:
        save_ledger_entry(dl, case.id_, 0)
        shutdown = threading.Event()

        async def scenario() -> list[str]:
            frames: list[str] = []
            stream = stream_case_ledger(
                dl,
                case.id_,
                actor_id=ACTOR,
                after_index=None,
                poll_seconds=POLL,
                is_disconnected=_never_disconnected,
                shutdown=shutdown,
            )
            frames.append(await anext(stream))
            save_ledger_entry(dl, case.id_, 1)
            frames.append(await asyncio.wait_for(anext(stream), 5))
            shutdown.set()
            frames.extend([f async for f in stream])
            return frames

        frames = asyncio.run(scenario())
        assert [_parse(f).get("id") for f in frames[:2]] == ["0", "1"]
        assert frames[2:] == [format_close_event()]

    def test_a_quiet_stream_sends_a_keepalive_comment(
        self, dl: SqliteDataLayer, case: VulnerabilityCase
    ) -> None:
        """A follower reading with a timeout sees a quiet case as live."""
        save_ledger_entry(dl, case.id_, 0)
        shutdown = threading.Event()

        async def scenario() -> list[str]:
            stream = stream_case_ledger(
                dl,
                case.id_,
                actor_id=ACTOR,
                after_index=None,
                poll_seconds=POLL,
                is_disconnected=_never_disconnected,
                shutdown=shutdown,
                keepalive_seconds=POLL,
            )
            frames = [await anext(stream)]
            frames.append(await asyncio.wait_for(anext(stream), 5))
            shutdown.set()
            frames.extend([f async for f in stream])
            return frames

        frames = asyncio.run(scenario())
        assert _parse(frames[0]).get("id") == "0"
        assert frames[1] == format_keepalive_comment()
        assert frames[1].startswith(":")
        assert frames[-1] == format_close_event()

    def test_the_test_readers_skip_a_keepalive_as_a_client_does(self) -> None:
        """A keepalive between two events is read as no event at all."""
        body = format_keepalive_comment() + format_close_event()
        assert parse_sse_body(body) == [{"event": "close", "data": ""}]
        lines = iter(body.split("\n"))
        assert read_sse_event(lines) == {"event": "close", "data": ""}

    def test_the_keepalive_comes_after_its_quiet_polls_counted_from_an_entry(
        self, dl: SqliteDataLayer, case: VulnerabilityCase
    ) -> None:
        """Three quiet polls after the entry, never in the poll after it."""
        save_ledger_entry(dl, case.id_, 0)
        shutdown = threading.Event()
        polls: list[None] = []

        async def counting() -> bool:
            polls.append(None)
            return False

        async def scenario() -> list[tuple[str, int]]:
            stream = stream_case_ledger(
                dl,
                case.id_,
                actor_id=ACTOR,
                after_index=None,
                poll_seconds=POLL,
                is_disconnected=counting,
                shutdown=shutdown,
                keepalive_seconds=3 * POLL,
            )
            frames = []
            for _ in range(2):
                frame = await asyncio.wait_for(anext(stream), 5)
                frames.append((frame, len(polls)))
            shutdown.set()
            rest = [f async for f in stream]
            assert rest[-1] == format_close_event()
            return frames

        (entry, at_entry), (keepalive, at_keepalive) = asyncio.run(scenario())
        assert _parse(entry).get("id") == "0"
        assert keepalive == format_keepalive_comment()
        assert at_keepalive - at_entry == 3

    def test_disconnect_ends_the_stream_without_a_close_event(
        self,
        dl: SqliteDataLayer,
        case: VulnerabilityCase,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        save_ledger_entry(dl, case.id_, 0)
        calls: int = 0

        async def disconnects_on_second_check() -> bool:
            nonlocal calls
            calls += 1
            return calls >= 2

        with caplog.at_level(logging.INFO):
            frames = asyncio.run(
                _collect(
                    dl,
                    case.id_,
                    shutdown=threading.Event(),
                    is_disconnected=disconnects_on_second_check,
                )
            )
        assert [_parse(f).get("id") for f in frames] == ["0"]
        assert calls == 2
        assert "client disconnected" in caplog.text

    def test_a_failing_read_is_logged_as_a_failure_not_a_disconnect(
        self,
        dl: SqliteDataLayer,
        case: VulnerabilityCase,
        caplog: pytest.LogCaptureFixture,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        def broken(*_args: object, **_kwargs: object) -> Never:
            raise RuntimeError("store unavailable")

        monkeypatch.setattr(dl, "list_objects", broken)
        with caplog.at_level(logging.INFO):
            with pytest.raises(RuntimeError, match="store unavailable"):
                asyncio.run(_collect(dl, case.id_))
        assert "stream failed" in caplog.text
        assert "client disconnected" not in caplog.text

    def test_shutdown_is_logged_as_the_close_reason(
        self,
        dl: SqliteDataLayer,
        case: VulnerabilityCase,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        with caplog.at_level(logging.INFO):
            asyncio.run(_collect(dl, case.id_))
        assert f"Ledger stream opened (actor_id={ACTOR}" in caplog.text
        assert "server shutting down" in caplog.text


class TestInstallShutdownSignalHook:
    @pytest.fixture
    def saved_handlers(self) -> Iterator[None]:
        saved = {
            s: signal.getsignal(s) for s in (signal.SIGINT, signal.SIGTERM)
        }
        yield
        for sig, handler in saved.items():
            signal.signal(sig, handler)

    @pytest.fixture
    def on_main_thread(self) -> None:
        if threading.current_thread() is not threading.main_thread():
            pytest.fail("signal hook tests must run on the main thread")

    @pytest.mark.usefixtures("saved_handlers", "on_main_thread")
    def test_chains_onto_the_server_handler(self) -> None:
        received: list[int] = []

        def server_exit(signum: int, frame: FrameType | None) -> None:
            received.append(signum)

        signal.signal(signal.SIGTERM, server_exit)
        shutdown = threading.Event()
        undo = install_shutdown_signal_hook(shutdown)

        hook = signal.getsignal(signal.SIGTERM)
        assert callable(hook)
        assert hook is not server_exit
        hook(signal.SIGTERM, None)

        assert shutdown.is_set()
        assert received == [signal.SIGTERM]
        undo()
        assert signal.getsignal(signal.SIGTERM) is server_exit

    @pytest.mark.usefixtures("saved_handlers", "on_main_thread")
    def test_default_disposition_is_left_alone(self) -> None:
        signal.signal(signal.SIGTERM, signal.SIG_DFL)
        undo = install_shutdown_signal_hook(threading.Event())
        assert signal.getsignal(signal.SIGTERM) is signal.SIG_DFL
        undo()
        assert signal.getsignal(signal.SIGTERM) is signal.SIG_DFL

    @pytest.mark.usefixtures("saved_handlers", "on_main_thread")
    def test_undo_does_not_clobber_a_later_handler(self) -> None:
        def server_exit(signum: int, frame: FrameType | None) -> None:
            pass

        def later(signum: int, frame: FrameType | None) -> None:
            pass

        signal.signal(signal.SIGTERM, server_exit)
        undo = install_shutdown_signal_hook(threading.Event())
        signal.signal(signal.SIGTERM, later)
        undo()
        assert signal.getsignal(signal.SIGTERM) is later

    @pytest.mark.usefixtures("saved_handlers")
    def test_off_the_main_thread_installs_nothing(self) -> None:
        before = signal.getsignal(signal.SIGINT)
        result: list[object] = []

        def worker() -> None:
            undo = install_shutdown_signal_hook(threading.Event())
            undo()
            result.append(signal.getsignal(signal.SIGINT))

        thread = threading.Thread(target=worker)
        thread.start()
        thread.join()
        assert result == [before]


def test_the_keepalive_is_well_inside_the_shadow_readers_read_timeout() -> (
    None
):
    """A quiet followed case keeps its connection (#6531)."""
    assert 2 * KEEPALIVE_SECONDS <= DEFAULT_READ_TIMEOUT
