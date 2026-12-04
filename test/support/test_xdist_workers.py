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

"""``-n auto`` is sized to the container's cgroup limits, not the host's cores."""

from pathlib import Path
from types import SimpleNamespace

import pytest

from test import conftest as root_conftest
from test.support import xdist_workers
from test.support.xdist_workers import (
    AGENT_RESERVE_BYTES,
    AGENTS_PER_CONTAINER_ENV,
    CHILD_MEMORY_BYTES,
    WORKER_MEMORY_BYTES,
    agents_per_container,
    cgroup_cpu_limit,
    cgroup_memory_limit,
    child_process_budget,
    worker_count,
)

GIB = 1024**3


@pytest.fixture(autouse=True)
def _one_agent_unless_stated(monkeypatch: pytest.MonkeyPatch) -> None:
    """Pin the tests to one agent, whatever the agent running them shares."""
    monkeypatch.delenv(AGENTS_PER_CONTAINER_ENV, raising=False)


def _cgroup(root: Path, **files: str) -> Path:
    for relative, content in files.items():
        path = root / relative.replace("__", "/")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content + "\n")
    return root


def test_cpu_quota_v2_rounds_up_to_whole_cpus(tmp_path: Path) -> None:
    assert (
        cgroup_cpu_limit(_cgroup(tmp_path, **{"cpu.max": "150000 100000"}))
        == 2
    )


def test_cpu_quota_v2_max_is_unlimited(tmp_path: Path) -> None:
    assert (
        cgroup_cpu_limit(_cgroup(tmp_path, **{"cpu.max": "max 100000"}))
        is None
    )


def test_cpu_quota_v1(tmp_path: Path) -> None:
    root = _cgroup(
        tmp_path,
        **{
            "cpu__cpu.cfs_quota_us": "400000",
            "cpu__cpu.cfs_period_us": "100000",
        },
    )
    assert cgroup_cpu_limit(root) == 4


def test_cpu_quota_v1_negative_is_unlimited(tmp_path: Path) -> None:
    root = _cgroup(
        tmp_path,
        **{"cpu__cpu.cfs_quota_us": "-1", "cpu__cpu.cfs_period_us": "100000"},
    )
    assert cgroup_cpu_limit(root) is None


@pytest.mark.parametrize(
    "files",
    [
        {"cpu.max": "garbage 100000"},
        {"cpu.max": "150000"},
        {"cpu.max": "150000 0"},
        {
            "cpu__cpu.cfs_quota_us": "garbage",
            "cpu__cpu.cfs_period_us": "100000",
        },
        {"memory.max": "garbage"},
        {"memory__memory.limit_in_bytes": "garbage"},
    ],
)
def test_unparseable_cgroup_text_means_no_limit(
    tmp_path: Path, files: dict[str, str]
) -> None:
    """Odd cgroup text must not raise: it would abort the pytest session."""
    root = _cgroup(tmp_path, **files)
    assert cgroup_cpu_limit(root) is None
    assert cgroup_memory_limit(root) is None
    assert worker_count(root, cpus=3) == 3


def test_no_cgroup_files_means_no_limit(tmp_path: Path) -> None:
    assert cgroup_cpu_limit(tmp_path) is None
    assert cgroup_memory_limit(tmp_path) is None


def test_memory_v2(tmp_path: Path) -> None:
    root = _cgroup(tmp_path, **{"memory.max": str(6 * GIB)})
    assert cgroup_memory_limit(root) == 6 * GIB


def test_memory_v2_max_is_unlimited(tmp_path: Path) -> None:
    assert (
        cgroup_memory_limit(_cgroup(tmp_path, **{"memory.max": "max"})) is None
    )


def test_memory_v1_unlimited_sentinel(tmp_path: Path) -> None:
    root = _cgroup(
        tmp_path, **{"memory__memory.limit_in_bytes": "9223372036854771712"}
    )
    assert cgroup_memory_limit(root) is None


def test_a_two_cpu_slot_gets_two_workers_on_a_twelve_core_host(
    tmp_path: Path,
) -> None:
    """The case that OOM-killed workers: the host's cores, the slot's limits."""
    root = _cgroup(
        tmp_path, **{"cpu.max": "200000 100000", "memory.max": str(6 * GIB)}
    )
    assert worker_count(root, cpus=12) == 2


def test_memory_caps_workers_below_the_cpu_limit(tmp_path: Path) -> None:
    root = _cgroup(
        tmp_path,
        **{
            "cpu.max": "800000 100000",
            "memory.max": str(3 * WORKER_MEMORY_BYTES + AGENT_RESERVE_BYTES),
        },
    )
    assert worker_count(root, cpus=12) == 3


def test_unlimited_container_uses_every_available_cpu(tmp_path: Path) -> None:
    assert worker_count(tmp_path, cpus=12) == 12


def test_never_fewer_than_one_worker(tmp_path: Path) -> None:
    root = _cgroup(tmp_path, **{"memory.max": str(WORKER_MEMORY_BYTES // 2)})
    assert worker_count(root, cpus=4) == 1


def _config(numprocesses: object) -> pytest.Config:
    return SimpleNamespace(option=SimpleNamespace(numprocesses=numprocesses))  # type: ignore[return-value]


def test_hook_returns_the_cgroup_sized_count(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("PYTEST_XDIST_AUTO_NUM_WORKERS", raising=False)
    monkeypatch.setattr(root_conftest, "worker_count", lambda **_: 3)
    assert root_conftest.pytest_xdist_auto_num_workers(_config("auto")) == 3


def test_hook_defers_to_the_explicit_env_var(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PYTEST_XDIST_AUTO_NUM_WORKERS", "5")
    assert root_conftest.pytest_xdist_auto_num_workers(_config("auto")) is None


def test_hook_leaves_logical_to_xdist(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("PYTEST_XDIST_AUTO_NUM_WORKERS", raising=False)
    assert (
        root_conftest.pytest_xdist_auto_num_workers(_config("logical")) is None
    )


def test_available_cpus_falls_back_without_affinity(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delattr(xdist_workers.os, "sched_getaffinity", raising=False)
    monkeypatch.setattr(xdist_workers.os, "cpu_count", lambda: 7)
    assert xdist_workers.available_cpus() == 7


def test_child_budget_is_one_workers_memory_not_the_hosts_cores(
    tmp_path: Path,
) -> None:
    """The defect #5184 fixed: the fan-out was sized from the core count.

    Sixteen cores and no cgroup limit gave sixteen children beside sixteen
    xdist workers; the budget is what one worker's memory pays for instead.
    """
    assert child_process_budget(tmp_path, cpus=16) == (
        WORKER_MEMORY_BYTES // CHILD_MEMORY_BYTES
    )


def test_child_budget_cannot_exceed_the_slots_worker_count(
    tmp_path: Path,
) -> None:
    """A two-CPU slot runs two children, not one worker's memory worth."""
    root = _cgroup(
        tmp_path, **{"cpu.max": "200000 100000", "memory.max": str(6 * GIB)}
    )
    assert worker_count(root, cpus=16) == 2
    assert child_process_budget(root, cpus=16) == 2


def test_child_budget_is_never_below_one(tmp_path: Path) -> None:
    """A slot too small for one worker still runs one child, not zero."""
    root = _cgroup(tmp_path, **{"memory.max": str(WORKER_MEMORY_BYTES // 2)})
    assert child_process_budget(root, cpus=4) == 1


def _six_cpu_twelve_gib(root: Path) -> Path:
    """The shared devcontainer the agent-count tests are pinned to (#6797)."""
    return _cgroup(
        root, **{"cpu.max": "600000 100000", "memory.max": str(12 * GIB)}
    )


@pytest.mark.parametrize(("agents", "expected"), [(1, 6), (2, 3), (3, 2)])
def test_each_agent_gets_its_share_of_a_six_cpu_twelve_gib_container(
    tmp_path: Path, agents: int, expected: int
) -> None:
    """Three agents with six workers each OOM-killed workers (#6797).

    One agent: 12 GiB less the reserve pays for seven workers, capped at six
    CPUs.  Two: three CPUs, and (6 - 1) GiB pays for three.  Three: two CPUs,
    and (4 - 1) GiB pays for two.
    """
    root = _six_cpu_twelve_gib(tmp_path)
    assert worker_count(root, cpus=16, agents=agents) == expected


@pytest.mark.parametrize(("agents", "expected"), [(1, 6), (2, 3), (3, 2)])
def test_unlimited_memory_shares_only_the_cpus(
    tmp_path: Path, agents: int, expected: int
) -> None:
    root = _cgroup(
        tmp_path, **{"cpu.max": "600000 100000", "memory.max": "max"}
    )
    assert worker_count(root, cpus=16, agents=agents) == expected


def test_unlimited_container_shares_the_available_cpus(tmp_path: Path) -> None:
    assert worker_count(tmp_path, cpus=12, agents=3) == 4


def test_a_share_smaller_than_one_budget_still_gets_one_worker(
    tmp_path: Path,
) -> None:
    root = _cgroup(
        tmp_path, **{"cpu.max": "600000 100000", "memory.max": str(2 * GIB)}
    )
    assert worker_count(root, cpus=16, agents=3) == 1


def test_more_agents_than_cpus_still_gets_one_worker(tmp_path: Path) -> None:
    root = _six_cpu_twelve_gib(tmp_path)
    assert worker_count(root, cpus=16, agents=8) == 1


def test_the_reserve_comes_off_each_agents_memory_share(
    tmp_path: Path,
) -> None:
    """The share is ``memory / agents - reserve``, then the worker budget."""
    share = 3 * WORKER_MEMORY_BYTES + AGENT_RESERVE_BYTES
    root = _cgroup(tmp_path, **{"memory.max": str(2 * share)})
    assert worker_count(root, cpus=16, agents=2) == 3
    root = _cgroup(tmp_path, **{"memory.max": str(2 * share - 2)})
    assert worker_count(root, cpus=16, agents=2) == 2


def test_agent_count_is_read_from_the_named_setting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _six_cpu_twelve_gib(tmp_path)
    monkeypatch.setenv(AGENTS_PER_CONTAINER_ENV, "3")
    assert agents_per_container() == 3
    assert worker_count(root, cpus=16) == 2


@pytest.mark.parametrize("value", [None, ""])
def test_an_unset_agent_count_means_one_agent(
    monkeypatch: pytest.MonkeyPatch, value: str | None
) -> None:
    if value is None:
        monkeypatch.delenv(AGENTS_PER_CONTAINER_ENV, raising=False)
    else:
        monkeypatch.setenv(AGENTS_PER_CONTAINER_ENV, value)
    assert agents_per_container() == 1


@pytest.mark.parametrize("value", ["0", "-2", "two", "1.5"])
def test_a_malformed_agent_count_is_refused_by_name(
    monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    """A typo must not silently size the run as if it had the container."""
    monkeypatch.setenv(AGENTS_PER_CONTAINER_ENV, value)
    with pytest.raises(ValueError, match=AGENTS_PER_CONTAINER_ENV):
        agents_per_container()


def test_hook_reports_a_malformed_agent_count_as_a_usage_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("PYTEST_XDIST_AUTO_NUM_WORKERS", raising=False)
    monkeypatch.setenv(AGENTS_PER_CONTAINER_ENV, "zero")
    with pytest.raises(pytest.UsageError, match=AGENTS_PER_CONTAINER_ENV):
        root_conftest.pytest_xdist_auto_num_workers(_config("auto"))


def test_child_budget_is_capped_by_the_agents_share(tmp_path: Path) -> None:
    root = _six_cpu_twelve_gib(tmp_path)
    assert child_process_budget(root, cpus=16, agents=3) == 2


@pytest.mark.parametrize("agents", [0, -1])
def test_an_explicit_agent_count_below_one_is_refused(
    tmp_path: Path, agents: int
) -> None:
    with pytest.raises(ValueError, match=AGENTS_PER_CONTAINER_ENV):
        worker_count(tmp_path, cpus=4, agents=agents)


def test_configure_reports_a_malformed_agent_count_as_a_usage_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``-n 0`` never reaches the ``-n auto`` hook, so configure checks it."""
    monkeypatch.setenv(AGENTS_PER_CONTAINER_ENV, "two")
    config = SimpleNamespace(addinivalue_line=lambda *_: None)
    with pytest.raises(pytest.UsageError, match=AGENTS_PER_CONTAINER_ENV):
        # A stand-in config: configure reads only addinivalue_line.
        root_conftest.pytest_configure(config)  # pyright: ignore[reportArgumentType]
