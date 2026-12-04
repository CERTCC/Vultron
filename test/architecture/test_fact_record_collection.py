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

"""The fact record is built at collection, in parallel, only when a
selected test uses it (#6959).

A full build takes about 13.5 s of CPU, over TB-13-004's 10 s tier, so it
must not run inside a ratchet's time budget.  The root ``conftest.py``
builds it in ``pytest_collection_finish`` when a selected test's module
reaches the record, and the build deals its files out to child processes
while the run's other workers wait on its lock.

Spec: ``specs/testability.yaml`` TB-13-004, TB-13-011, TB-13-015, TB-13-016.
"""

import sys
from pathlib import Path
from types import ModuleType

import pytest

from test import conftest
from test.architecture import _corpus, _fact_record, _record_build_faults

#: A root of about a hundred files, big enough to deal out to two children.
_SUPPORT = (_corpus.REPO_ROOT / "test" / "support",)


def _module(name: str, **bindings: object) -> ModuleType:
    module = ModuleType(name)
    vars(module).update(bindings)
    return module


@pytest.fixture
def modules(monkeypatch: pytest.MonkeyPatch) -> dict[str, ModuleType]:
    """Four throwaway ``test`` modules registered in ``sys.modules``: one
    binds the record, one a helper that binds a record function, one only
    the corpus, and one outside the ``test`` package that binds the
    record."""
    helper = _module("test.fake_helper", facts_of=_fact_record.facts_of)
    found = {
        "direct": _module("test.fake_direct", record=_fact_record),
        "helper": helper,
        "through_helper": _module("test.fake_through", helper=helper),
        "corpus_only": _module("test.fake_corpus_only", corpus=_corpus),
        "outside": _module("elsewhere.fake", record=_fact_record),
    }
    for module in found.values():
        monkeypatch.setitem(sys.modules, module.__name__, module)
    return found


@pytest.mark.parametrize("name", ["direct", "helper", "through_helper"])
def test_a_module_reaching_the_record_uses_it(
    modules: dict[str, ModuleType], name: str
) -> None:
    """A module binding the record, a value of it, or a ``test`` module
    that does, uses the record."""
    assert _fact_record.any_uses_record([modules[name]])


def test_a_module_reaching_only_the_corpus_does_not_use_it(
    modules: dict[str, ModuleType],
) -> None:
    """Binding the corpus is not using the record, and a module outside the
    ``test`` package is not followed."""
    assert not _fact_record.any_uses_record([modules["corpus_only"]])
    assert not _fact_record.any_uses_record([modules["outside"]])
    assert not _fact_record.any_uses_record([])


def test_this_module_uses_the_record() -> None:
    """The real module graph is read the same way."""
    assert _fact_record.any_uses_record([sys.modules[__name__]])
    assert not _fact_record.any_uses_record([sys.modules[_corpus.__name__]])


class _Item:
    """The part of a ``pytest.Function`` the hook reads: a test item that
    is not a function, a doctest say, has no ``module``."""

    def __init__(self, module: ModuleType) -> None:
        self.module = module


@pytest.fixture
def builds(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Each run-record build the hook asks for, recorded, not run."""
    asked: list[str] = []

    def ensure_run_record() -> bool:
        asked.append("built")
        return True

    monkeypatch.setattr(_fact_record, "ensure_run_record", ensure_run_record)
    return asked


@pytest.mark.spec("TB-13-015")
def test_the_hook_builds_when_a_selected_test_uses_the_record(
    modules: dict[str, ModuleType], builds: list[str]
) -> None:
    items = [_Item(modules["corpus_only"]), _Item(modules["through_helper"])]
    assert conftest.build_fact_record_for(items) is True  # type: ignore[arg-type]
    assert builds == ["built"]


@pytest.mark.spec("TB-13-016")
def test_the_hook_builds_nothing_when_no_selected_test_uses_it(
    modules: dict[str, ModuleType], builds: list[str]
) -> None:
    items = [_Item(modules["corpus_only"])]
    assert conftest.build_fact_record_for(items) is False  # type: ignore[arg-type]
    assert builds == []


@pytest.mark.spec("TB-13-016")
def test_the_hook_builds_nothing_when_collection_never_loaded_the_record(
    modules: dict[str, ModuleType],
    builds: list[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The record module is looked up, not imported."""
    monkeypatch.delitem(sys.modules, _fact_record.__name__)
    items = [_Item(modules["direct"])]
    assert conftest.build_fact_record_for(items) is False  # type: ignore[arg-type]
    assert _fact_record.__name__ not in sys.modules
    assert builds == []


def test_the_run_record_is_built_in_the_run_directory(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """``ensure_run_record`` builds the corpus record in the run's
    directory with the child budget, and builds nothing outside a run."""
    calls: list[tuple[Path, tuple[Path, ...], int]] = []

    def ensure_record(
        directory: Path, roots: tuple[Path, ...], *, processes: int
    ) -> bool:
        calls.append((directory, roots, processes))
        return True

    monkeypatch.setattr(_fact_record, "ensure_record", ensure_record)
    monkeypatch.setattr(_fact_record, "build_processes", lambda: 3)
    monkeypatch.setattr(
        _fact_record.run_directory, "shared_run_directory", lambda: tmp_path
    )
    assert _fact_record.ensure_run_record() is True
    assert calls == [(tmp_path, _corpus.SCAN_ROOTS, 3)]

    monkeypatch.setattr(
        _fact_record.run_directory, "shared_run_directory", lambda: None
    )
    assert _fact_record.ensure_run_record() is False
    assert len(calls) == 1


def _two_children() -> int:
    """Two child processes, or a skip when this agent's share of the
    container allows fewer (``notes/testing-pitfalls.md``, #5184)."""
    if _fact_record.build_processes() < 2:
        pytest.skip("the child budget is below two processes")
    return 2


def test_a_parallel_build_equals_a_serial_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Dealt out to two child processes, the record holds the same facts
    in the same order as one process's build."""
    children = _two_children()
    serial = _fact_record.build(_SUPPORT)
    monkeypatch.setattr(_fact_record, "PARALLEL_FLOOR", 2)
    parallel = _fact_record.build(_SUPPORT, processes=children)
    assert list(parallel) == list(serial)
    assert parallel == serial
    assert len(serial) > 2


def test_a_small_build_starts_no_child(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Below the floor the build runs in its own process."""

    def no_pool(*args: object, **kwargs: object) -> None:
        raise AssertionError("a child process was started")

    monkeypatch.setattr(_fact_record, "ProcessPoolExecutor", no_pool)
    assert _fact_record.build(_SUPPORT, processes=4)


def test_the_build_takes_the_child_budget() -> None:
    """The build is sized from the cgroup, never from ``os.cpu_count()``."""
    assert (
        _fact_record.build_processes()
        == _fact_record.xdist_workers.child_process_budget()
    )


@pytest.mark.spec("TB-13-012", "TB-13-013")
def test_a_child_that_fails_leaves_nothing_and_releases_the_lock(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A child process whose share of a parallel build raises fails the
    build with its error, leaves no file and holds no lock: the next build
    runs."""
    children = _two_children()
    with monkeypatch.context() as patched:
        patched.setattr(_fact_record, "PARALLEL_FLOOR", 2)
        patched.setattr(
            _fact_record, "_facts_of_paths", _record_build_faults.fail_in_child
        )
        with pytest.raises(_record_build_faults.ChildBuildFailed):
            _fact_record.ensure_record(tmp_path, _SUPPORT, processes=children)
    assert list(tmp_path.iterdir()) == []
    assert _fact_record.ensure_record(tmp_path, _SUPPORT) is True


def test_a_record_read_at_import_is_built_with_the_child_budget(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A ratchet module that reads the record while it is collected asks
    first in its run, so its build takes the child budget, as the hook's
    does."""
    asked: list[tuple[Path | None, int]] = []

    def load_record(
        directory: Path | None, roots: tuple[Path, ...], *, processes: int
    ) -> dict[Path, _fact_record.FileFacts]:
        asked.append((directory, processes))
        return {}

    monkeypatch.setattr(_fact_record, "load_record", load_record)
    monkeypatch.setattr(_fact_record, "build_processes", lambda: 3)
    _fact_record._record_for.cache_clear()
    try:
        _fact_record._record_for(tmp_path)
    finally:
        _fact_record._record_for.cache_clear()
    assert asked == [(tmp_path, 3)]


def test_load_record_passes_its_processes_to_the_build(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """``load_record`` builds on disk and in memory with the processes it
    is given."""
    builds: list[int] = []
    real_build = _fact_record.build

    def build(
        roots: tuple[Path, ...], *, processes: int = 1
    ) -> dict[Path, _fact_record.FileFacts]:
        builds.append(processes)
        return real_build(roots)

    monkeypatch.setattr(_fact_record, "build", build)
    small = (
        _corpus.REPO_ROOT
        / "test"
        / "architecture"
        / "_record_build_faults.py",
    )
    _fact_record.load_record(tmp_path, small, processes=3)
    _fact_record.load_record(None, small, processes=2)
    assert builds == [3, 2]
