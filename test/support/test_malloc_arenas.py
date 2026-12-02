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

"""Tests for the test processes' malloc arena cap (#6727)."""

import platform
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from test.support import malloc_arenas
from test.support.child_env import child_env
from test.support.malloc_arenas import (
    ARENA_ENV,
    ARENA_LIMIT,
    cap_malloc_arenas,
    malloc_arena_count,
)

glibc_only = pytest.mark.skipif(
    platform.libc_ver()[0] != "glibc",
    reason="malloc arenas are a glibc feature",
)

#: More threads than the cap, all allocating at once, so an uncapped glibc
#: gives most of them an arena of their own.
_THREADS = 16


def _allocate_on_busy_threads() -> None:
    """Run :data:`_THREADS` threads that allocate together, then free."""
    start = threading.Barrier(_THREADS)

    def allocate() -> None:
        start.wait()
        held = [bytearray(1024) for _ in range(5000)]
        del held

    threads = [threading.Thread(target=allocate) for _ in range(_THREADS)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()


_CHILD = """
import sys
from test.support.malloc_arenas import cap_malloc_arenas, malloc_arena_count
from test.support.test_malloc_arenas import _allocate_on_busy_threads

if sys.argv[1] == "cap":
    assert cap_malloc_arenas()
_allocate_on_busy_threads()
print(malloc_arena_count())
"""


def _arenas_in_a_child(tmp_path: Path, mode: str) -> int:
    """The arena count a fresh process reports after busy threads ran."""
    script = tmp_path / "child.py"
    script.write_text(_CHILD, encoding="utf-8")
    env = child_env()
    env.pop(ARENA_ENV, None)
    done = subprocess.run(
        [sys.executable, str(script), mode],
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    )
    return int(done.stdout.strip())


@glibc_only
def test_a_capped_process_shares_its_arenas_across_threads(tmp_path):
    assert _arenas_in_a_child(tmp_path, "cap") <= ARENA_LIMIT


@glibc_only
def test_an_uncapped_process_grows_an_arena_per_busy_thread(tmp_path):
    """The control: without the cap the same threads spread over more arenas.

    So the capped test's bound is the cap's doing, not the workload's.
    """
    assert _arenas_in_a_child(tmp_path, "none") > ARENA_LIMIT


@glibc_only
def test_this_test_process_runs_under_the_cap():
    """The root conftest capped this process (a worker, under ``-n``)."""
    _allocate_on_busy_threads()
    assert malloc_arena_count() <= ARENA_LIMIT


def test_an_arena_limit_in_the_environment_wins(monkeypatch):
    monkeypatch.setenv(ARENA_ENV, "4")
    assert cap_malloc_arenas() is False


def test_another_libc_is_left_alone(monkeypatch):
    monkeypatch.delenv(ARENA_ENV, raising=False)
    monkeypatch.setattr(malloc_arenas.platform, "libc_ver", lambda: ("", ""))
    assert cap_malloc_arenas() is False


def test_another_libc_has_no_arena_count(monkeypatch):
    monkeypatch.setattr(malloc_arenas.platform, "libc_ver", lambda: ("", ""))
    with pytest.raises(OSError, match="glibc"):
        malloc_arena_count()


@pytest.mark.parametrize("limit", [0, -1])
def test_a_limit_below_one_is_refused(limit):
    with pytest.raises(ValueError, match="at least 1"):
        cap_malloc_arenas(limit)


class _RefusingLibc:
    """A glibc whose ``mallopt`` refuses every setting, as it returns 0."""

    @staticmethod
    def mallopt(param: int, value: int) -> int:
        return 0


def test_a_refused_cap_raises(monkeypatch):
    monkeypatch.delenv(ARENA_ENV, raising=False)
    monkeypatch.setattr(
        malloc_arenas.platform, "libc_ver", lambda: ("glibc", "2.36")
    )
    monkeypatch.setattr(
        malloc_arenas.ctypes, "CDLL", lambda name: _RefusingLibc()
    )
    with pytest.raises(OSError, match="refused"):
        cap_malloc_arenas()
