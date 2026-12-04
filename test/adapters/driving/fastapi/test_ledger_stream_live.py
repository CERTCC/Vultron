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

"""Integration tests: the demo ledger stream against a real uvicorn server.

``TestClient`` reads a response to its end, so it cannot follow a stream that
stays open; these tests serve the app with uvicorn and read the stream over a
socket (ADR-0104 § Validation, #3641 AC-4).
"""

import json
import logging
import signal
import socket
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx2 as httpx
import pytest
import uvicorn

from test.adapters.driving.fastapi import ledger_stream_server as srv
from test.adapters.driving.fastapi.sse_helpers import read_sse_event
from test.support.child_env import child_env
from vultron.adapters.driven.datalayer_sqlite import (
    SqliteDataLayer,
    reset_datalayer,
)
from vultron.adapters.utils import strip_id_prefix
from vultron.config import config_override

pytestmark = pytest.mark.integration

REPO_ROOT = Path(__file__).resolve().parents[4]
STREAM_PATH = (
    f"/api/v2/actors/{srv.ACTOR_ID}/demo/cases/"
    f"{strip_id_prefix(srv.CASE_ID)}/log/stream"
)


def _wait_until(predicate: Callable[[], bool], timeout: float = 10.0) -> None:
    deadline = time.monotonic() + timeout
    while not predicate():
        if time.monotonic() > deadline:
            raise AssertionError("condition not met before timeout")
        time.sleep(0.02)


@pytest.fixture
def stream_dl() -> Iterator[SqliteDataLayer]:
    reset_datalayer(srv.ACTOR_ID)
    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=srv.ACTOR_ID)
    dl.clear_all()
    yield dl
    dl.close()
    reset_datalayer(srv.ACTOR_ID)


@pytest.fixture
def base_url(stream_dl: SqliteDataLayer) -> Iterator[str]:
    """Serve :func:`srv.build_app` with uvicorn on a worker thread.

    Off the main thread no signal hook is installed, and uvicorn runs
    lifespan shutdown only after open connections close, so a test MUST close
    every stream it opens before this fixture sets ``should_exit``.
    """
    with config_override(
        VULTRON_MODE="prototype",
        VULTRON_SERVER__LEDGER_STREAM_POLL_SECONDS="0.05",
    ):
        app = srv.build_app(stream_dl)
        config = uvicorn.Config(
            app, host="127.0.0.1", port=0, log_level="warning", lifespan="on"
        )
        server = uvicorn.Server(config)
        thread = threading.Thread(target=server.run, daemon=True)
        # The sync-log-entry fan-out runs as a background task; keep it off
        # the network.
        with patch(
            "vultron.adapters.driving.fastapi.outbox_handler.drain.get_default_emitter",
            return_value=AsyncMock(),
        ):
            thread.start()
            _wait_until(lambda: server.started)
            port = server.servers[0].sockets[0].getsockname()[1]
            yield f"http://127.0.0.1:{port}"
            server.should_exit = True
            thread.join(timeout=15)
    assert not thread.is_alive(), "uvicorn did not shut down"


def _commit(client: httpx.Client, label: str) -> int:
    """Commit one demo entry; *label* names its object, so each is distinct.

    The entry's semantic type is the registry's, never the caller's
    (ADR-0140), and one object id repeated commits one entry (ID-04-004).
    """
    response = client.post(
        f"/api/v2/actors/{srv.ACTOR_ID}/demo/sync-log-entry",
        json={"case_id": srv.CASE_ID, "object_id": f"{srv.CASE_ID}#{label}"},
    )
    assert response.status_code == 202, response.text
    return int(response.json()["log_index"])


def test_connect_replay_commit_receive_disconnect(
    base_url: str, caplog: pytest.LogCaptureFixture
) -> None:
    """AC-4: connect → existing entries → commit → receive it → disconnect."""
    with httpx.Client(base_url=base_url, timeout=10) as client:
        first = _commit(client, "before_connect_0")
        second = _commit(client, "before_connect_1")
        listed = client.get(
            f"/api/v2/actors/{srv.ACTOR_ID}/demo/cases/"
            f"{strip_id_prefix(srv.CASE_ID)}/log"
        ).json()

        with caplog.at_level(logging.INFO):
            with client.stream("GET", STREAM_PATH) as response:
                assert response.status_code == 200
                assert response.headers["content-type"].startswith(
                    "text/event-stream"
                )
                lines = response.iter_lines()

                replayed = [read_sse_event(lines), read_sse_event(lines)]
                assert [int(e["id"]) for e in replayed] == [first, second]
                assert [json.loads(e["data"]) for e in replayed] == listed

                third = _commit(client, "after_connect")
                pushed = read_sse_event(lines)
                assert int(pushed["id"]) == third
                pushed_entry = json.loads(pushed["data"])
                assert pushed_entry["semanticType"] == (
                    "announce_vulnerability_case"
                )
                assert pushed_entry["logObjectId"].endswith("#after_connect")
            # Leaving the block closes the connection.

            _wait_until(lambda: "client disconnected" in caplog.text)


# The waits below can add up to ~115s (60s readiness, 10s per stream read, 15s
# exit), too close to the 120s integration ceiling; this ceiling keeps headroom
# above them so an overrun fails this test by name instead of killing the
# session (#4868).
# Readiness gets 60s because the child's start-up passes 30s on a machine
# saturated by a full xdist run (#5468).
@pytest.mark.timeout(180)
def test_sigterm_sends_close_and_lets_the_server_exit(tmp_path: Path) -> None:
    """A real SIGTERM ends an open stream with ``event: close``.

    uvicorn waits for open connections before running lifespan shutdown, so
    without the signal hook this server would hang until the graceful
    shutdown timeout instead of exiting.
    """
    # Bound here and handed over with --fd, so no other xdist worker can take
    # the port between choosing it and the child binding it.
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    env = {
        **child_env(),
        "VULTRON_MODE": "prototype",
        "VULTRON_SERVER__LEDGER_STREAM_POLL_SECONDS": "0.05",
    }
    log_path = tmp_path / "uvicorn.log"
    with log_path.open("wb") as log:
        proc = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "--factory",
                "test.adapters.driving.fastapi.ledger_stream_server:make_seeded_app",
                "--fd",
                str(sock.fileno()),
                "--log-level",
                "warning",
            ],
            cwd=REPO_ROOT,
            env=env,
            stdout=log,
            stderr=subprocess.STDOUT,
            pass_fds=(sock.fileno(),),
        )
    try:
        url = f"http://127.0.0.1:{port}"

        def up() -> bool:
            try:
                httpx.get(f"{url}/api/v2/health/ready", timeout=0.5)
            except httpx.TransportError:
                return False
            return True

        _wait_until(up, timeout=60)
        with httpx.Client(base_url=url, timeout=10) as client:
            with client.stream("GET", STREAM_PATH) as response:
                assert response.status_code == 200
                lines = response.iter_lines()
                replayed = [
                    read_sse_event(lines) for _ in range(srv.SEEDED_ENTRIES)
                ]
                assert [e["id"] for e in replayed] == ["0", "1"]

                proc.send_signal(signal.SIGTERM)

                assert read_sse_event(lines) == {"event": "close", "data": ""}
        # uvicorn's default graceful-shutdown timeout is unbounded, so an exit
        # at all means the stream let go.  After a clean shutdown uvicorn
        # re-raises the signal it caught, hence -SIGTERM rather than 0.
        assert proc.wait(timeout=15) in (0, -signal.SIGTERM)
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()
        sock.close()
        # Surfaced in the failure report when an assertion above failed.
        print(log_path.read_text(errors="replace"))
