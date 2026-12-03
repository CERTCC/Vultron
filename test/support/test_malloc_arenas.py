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
    ARENA_TUNABLE,
    ARENAS_AT_CAP,
    TUNABLES_ENV,
    cap_malloc_arenas,
    environment_sets_arena_limit,
    is_glibc,
    malloc_arena_count,
)

glibc_only = pytest.mark.skipif(
    not is_glibc(), reason="malloc arenas are a glibc feature"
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
    env.pop(TUNABLES_ENV, None)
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
def test_a_capped_process_shares_its_arenas_across_threads(
    tmp_path: Path,
) -> None:
    assert _arenas_in_a_child(tmp_path, "cap") <= ARENA_LIMIT


@glibc_only
def test_an_uncapped_process_grows_an_arena_per_busy_thread(
    tmp_path: Path,
) -> None:
    """The control: without the cap the same threads spread over more arenas.

    So the capped test's bound is the cap's doing, not the workload's.
    """
    assert _arenas_in_a_child(tmp_path, "none") > ARENA_LIMIT


@glibc_only
def test_this_test_process_runs_under_the_cap(
    request: pytest.FixtureRequest,
) -> None:
    """The root conftest capped this process (a worker, under ``-n``).

    The arenas held when the cap was set stay (under xdist, execnet's own
    thread holds one), so the bound is the larger of those and the cap.
    """
    if environment_sets_arena_limit():
        pytest.skip("the environment sets this run's arena limit")
    at_cap = request.config.stash.get(ARENAS_AT_CAP, None)
    assert at_cap is not None, "the root conftest did not cap this process"
    _allocate_on_busy_threads()
    assert malloc_arena_count() <= max(ARENA_LIMIT, at_cap)


@pytest.fixture
def on_glibc(monkeypatch: pytest.MonkeyPatch) -> None:
    """Report glibc with no arena limit in the environment."""
    monkeypatch.delenv(ARENA_ENV, raising=False)
    monkeypatch.delenv(TUNABLES_ENV, raising=False)
    monkeypatch.setattr(malloc_arenas, "is_glibc", lambda: True)


def test_an_arena_limit_in_the_environment_wins(
    on_glibc: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(ARENA_ENV, "4")
    assert cap_malloc_arenas() is False


def test_an_arena_tunable_in_the_environment_wins(
    on_glibc: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(
        TUNABLES_ENV, f"glibc.malloc.tcache_count=0:{ARENA_TUNABLE}=4"
    )
    assert cap_malloc_arenas() is False


def test_another_tunable_leaves_the_cap_to_the_conftest(
    on_glibc: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(TUNABLES_ENV, "glibc.malloc.tcache_count=0")
    assert environment_sets_arena_limit() is False


def test_another_libc_is_left_alone(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(ARENA_ENV, raising=False)
    monkeypatch.setattr(malloc_arenas, "is_glibc", lambda: False)
    assert cap_malloc_arenas() is False


def test_another_libc_has_no_arena_count(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(malloc_arenas, "is_glibc", lambda: False)
    with pytest.raises(OSError, match="glibc"):
        malloc_arena_count()


@pytest.mark.parametrize("error", [ValueError, OSError])
def test_a_libc_with_no_gnu_version_is_not_glibc(
    monkeypatch: pytest.MonkeyPatch, error: type[OSError | ValueError]
) -> None:
    def refuse(name: str) -> str:
        raise error(name)

    monkeypatch.setattr(malloc_arenas.os, "confstr", refuse)
    assert is_glibc() is False


@pytest.mark.parametrize("limit", [0, -1])
def test_a_limit_below_one_is_refused(limit: int) -> None:
    with pytest.raises(ValueError, match="at least 1"):
        cap_malloc_arenas(limit)


class _FakeFunction:
    """A ctypes function stand-in that accepts ``argtypes``/``restype``."""

    def __init__(self, result: int) -> None:
        self.result = result
        self.calls: list[tuple[object, ...]] = []

    def __call__(self, *args: object) -> int:
        self.calls.append(args)
        return self.result


class _FakeLibc:
    """A glibc whose calls return fixed results."""

    def __init__(
        self, mallopt: int = 1, fopen: int = 1, malloc_info: int = 0
    ) -> None:
        self.mallopt = _FakeFunction(mallopt)
        self.fopen = _FakeFunction(fopen)
        self.malloc_info = _FakeFunction(malloc_info)
        self.fclose = _FakeFunction(0)


def test_a_refused_cap_raises(
    on_glibc: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(malloc_arenas, "_libc", lambda: _FakeLibc(mallopt=0))
    with pytest.raises(OSError, match="refused"):
        cap_malloc_arenas()


def test_an_unopenable_report_raises(
    on_glibc: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(malloc_arenas, "_libc", lambda: _FakeLibc(fopen=0))
    with pytest.raises(OSError, match="could not open"):
        malloc_arena_count()


def test_a_failed_malloc_info_raises_and_closes_the_report(
    on_glibc: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    libc = _FakeLibc(malloc_info=-1)
    monkeypatch.setattr(malloc_arenas, "_libc", lambda: libc)
    with pytest.raises(OSError, match="malloc_info failed"):
        malloc_arena_count()
    assert libc.fclose.calls == [(1,)]
