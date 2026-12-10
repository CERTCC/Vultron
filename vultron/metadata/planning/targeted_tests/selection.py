"""Select the targeted test set for a set of changed paths."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from vultron.metadata.git_runner import GitRunner
from vultron.metadata.ontology import ONTOLOGY_GROUP
from vultron.metadata.planning.heavy_lock import under_heavy_lock
from vultron.metadata.planning.targeted_tests.index import (
    _is_test_file,
    _no_history,
    _tests_for,
    build_index,
)
from vultron.metadata.specs.backstop import (
    TEST_PREFIX,
    FileChange,
    TestFile,
    base_changed_paths,
    changed_paths,
    collect_git_changes,
)

#: Repository-root files that configure every test run (PAD-18-012).
SHARED_CONFIG_FILES = ("pyproject.toml", "uv.lock")


#: The package root runs on every ``vultron`` import, and no import of a
#: name from it can say which tests depend on what it does.
PACKAGE_ROOT = "vultron/__init__.py"


#: Files under ``test/`` that no test run reads.
_INERT_TEST_SUFFIXES = (".md",)


#: The wall-clock ceiling on every local gate run, and its exit status 124.
#: ``-k 30`` follows the ``SIGTERM`` with a ``SIGKILL`` should pytest not exit.
#: A run that hits it hung where no per-test timeout reaches, such as a C
#: call holding the GIL or a stuck xdist controller (#4809).
#: Stock macOS has no ``timeout``; there the command exits 127.
GATE_CEILING = ("timeout", "-k", "30", "1800")


#: The gate's marker expression. It replaces the ``-m 'not integration and
#: not ci_only'`` in ``addopts`` (pytest keeps the last ``-m``): the
#: integration tier runs, so an integration-marked test among the selected
#: files is not dropped (PAD-18-011), and the ``ci_only`` tier, the tests
#: that cannot fit their time or memory budget, stays CI's (#6855,
#: ``test/support/budgets.py``). CI's test parts pass ``-m ""`` and run both.
GATE_MARKERS = "not ci_only"


#: How long the gate waits for a heavy-check slot, in seconds (PAD-18-036).
#: When it runs out, the wrapper prints ``run-heavy: gave up after 300s`` and
#: exits :data:`~vultron.metadata.planning.heavy_lock.WAIT_EXPIRED` without
#: running a test. A gate that never started has found nothing, and CI's
#: required run tests the same files sooner than a long queue would, so the
#: pipeline skills push without it. It bounds the wait only; the run, once it
#: holds a slot, is bounded by :data:`GATE_CEILING` alone.
GATE_SLOT_WAIT = 300


#: The gate command: in one of the host's heavy-check slots, waiting at most
#: :data:`GATE_SLOT_WAIT` for one, then under :data:`GATE_CEILING`, so time
#: spent waiting for a slot is not charged to the run (#5947).  It installs
#: the ``ontology`` group, which a plain ``uv sync`` leaves out, so a
#: selected ontology test imports ``rdflib`` (IMPLTS-06-003, ADR-0238).
PYTEST_BASE = under_heavy_lock(
    (
        *GATE_CEILING,
        *("uv", "run", "--group", ONTOLOGY_GROUP, "pytest"),
        *("-n", "auto", "--tb=short"),
        *("-m", GATE_MARKERS),
    ),
    wait=GATE_SLOT_WAIT,
)


@dataclass(frozen=True)
class UnboundedPath:
    """A changed path no targeted set bounds, and why (PAD-18-012)."""

    path: str
    reason: str


@dataclass
class Selection:
    """The local gate for one branch diff.

    Every selection is a file list: no diff sends the gate to the full unit
    and integration suites, whatever paths it touches (PAD-18-003). It holds
    the change's own tests and nothing else: no directory is selected whole,
    and CI runs every directory in full (PAD-18-002). So a diff that maps to
    no test selects an empty list, and the gate has no test to run.
    """

    tests: list[str] = field(default_factory=list)
    #: Changed paths whose reach the selection cannot bound (PAD-18-012).
    #: Reported, never acted on: CI's required full run covers them.
    unbounded: list[UnboundedPath] = field(default_factory=list)
    #: Changed paths that selected no test at all.
    unmapped: list[str] = field(default_factory=list)


def shared_infrastructure(path: str) -> UnboundedPath | None:
    """Why no targeted set bounds *path* (PAD-18-012), or ``None``.

    Shared test infrastructure is ``conftest.py``,
    :data:`SHARED_CONFIG_FILES`, :data:`PACKAGE_ROOT`, and the test-support
    files — fixtures, factories, helpers, data files: anything under
    ``test/`` that is not itself a ``test_*.py`` file. Tests reach these in
    ways no import records: a fixture by parameter name, a data file by
    path, a configuration key by every run reading it.

    This holds in every directory under ``test/``, ``test/architecture/``
    and ``test/metadata/`` included: no directory is selected whole, so no
    directory's support files are bounded by the set (PAD-18-002).

    The answer is a report, not a verdict. The gate still runs the set it
    can select, and CI's required full run covers the reach beyond it
    (PAD-18-003, PAD-18-012).
    """
    if PurePosixPath(path).name == "conftest.py":
        return UnboundedPath(path, "conftest.py (shared test fixtures)")
    if path in SHARED_CONFIG_FILES:
        return UnboundedPath(path, "test configuration or dependencies")
    if path == PACKAGE_ROOT:
        return UnboundedPath(path, "package root (runs on every import)")
    if (
        path.startswith(TEST_PREFIX)
        and not _is_test_file(path)
        and not path.endswith(_INERT_TEST_SUFFIXES)
    ):
        return UnboundedPath(
            path, "test support file (fixture, factory, helper, or data)"
        )
    return None


def select_tests(
    paths: Iterable[str],
    changes: Iterable[FileChange],
    tests: dict[str, TestFile],
    exists: Callable[[str], bool],
    old_source: Callable[[str], str | None] = _no_history,
) -> Selection:
    """The targeted set for a branch diff.

    The set is what the import index maps — each changed test file, each
    test file importing a changed name, each changed module's mirror test —
    and nothing else (PAD-18-002): no path escalates it to the full suite
    (PAD-18-003). A path whose reach the index cannot bound is reported in
    :attr:`Selection.unbounded` instead, and CI covers it (PAD-18-012).

    Args:
        paths: Every path the branch diff changes, of any type.
        changes: The changed ``.py`` files under ``vultron/`` and ``test/``,
            with their changed lines (deleted files carry their old source).
        tests: The test index (:func:`build_index`).
        exists: Whether a repository-relative path exists in the work tree.
        old_source: A changed file's source at the merge base, or ``None``
            when it did not exist there.
    """
    selection = Selection()
    paths = sorted(set(paths))
    selection.unbounded = [
        found
        for found in (shared_infrastructure(p) for p in paths)
        if found is not None
    ]
    reported = {u.path for u in selection.unbounded}
    selected: set[str] = set()
    mapped: set[str] = set()
    for change in changes:
        found_tests = _tests_for(change, tests, exists, old_source)
        if found_tests or change.path.startswith(TEST_PREFIX):
            mapped.add(change.path)
        selected.update(found_tests)
    selection.tests = sorted(selected)
    selection.unmapped = [
        p
        for p in paths
        if p not in mapped
        and p not in reported
        and not (
            p.startswith(TEST_PREFIX) and p.endswith(_INERT_TEST_SUFFIXES)
        )
    ]
    return selection


def source_at(git: GitRunner, commit: str) -> Callable[[str], str | None]:
    """A reader of a file's source at *commit*; ``None`` when it is absent."""

    def read(path: str) -> str | None:
        if not git(["ls-tree", "--name-only", commit, "--", path]).strip():
            return None
        return git(["show", f"{commit}:{path}"])

    return read


def branch_selection(git: GitRunner, root: Path, start: str) -> Selection:
    """The targeted set for the branch diff from *start*, its merge base.

    The diff is the merge base against the working tree, so uncommitted and
    untracked work counts. One *start* serves every read, so a fetch between
    them cannot split the diff across two starting points. ``targeted-tests``
    prints this set, and ``pyright-changed`` type-checks the test files in it
    beside the changed files (PAD-18-026).
    """
    return select_tests(
        changed_paths(git, start),
        collect_git_changes(git, root, start),
        build_index(root),
        lambda p: (root / p).is_file(),
        source_at(git, start),
    )


def pytest_argv(selection: Selection) -> list[str]:
    """The pytest command for *selection*, integration marker enabled.

    ``-m`` :data:`GATE_MARKERS` replaces the default in ``addopts``: pytest
    keeps the last ``-m``, so integration-marked tests among the selected
    files are not deselected (PAD-18-011), and ``ci_only`` ones are, as CI
    runs them (#6855). It runs in a heavy-check slot, waiting at most
    :data:`GATE_SLOT_WAIT` for one, then under :data:`GATE_CEILING`.

    Raises:
        ValueError: when *selection* names no test. A path-free command runs
            the whole suite, which no local gate does (PAD-18-003), so an
            empty selection has no command rather than a dangerous one.
            :func:`gate_argv` is the caller that meets an empty selection,
            and it prints :data:`NO_TEST_GATE` instead.
    """
    if not selection.tests:
        raise ValueError(
            "a selection with no test has no gate command: a path-free "
            "pytest call runs the whole suite, which no local gate does "
            "(PAD-18-003)"
        )
    return list(PYTEST_BASE) + selection.tests


#: The gate command for a selection that names no test. It runs nothing
#: and exits 0, and says why in the gate log: the diff maps to no test, so
#: the local gate has nothing to run, and CI's required run tests the whole
#: tree (PAD-18-002, PAD-18-003).
NO_TEST_GATE = (
    "echo",
    "targeted-tests: no test file maps to this diff, so the local gate runs "
    "no test; CI runs every test",
)


def gate_argv(selection: Selection) -> list[str]:
    """The command ``targeted-tests --pytest`` prints for *selection*.

    :func:`pytest_argv` when the selection names a test, and
    :data:`NO_TEST_GATE` when it names none. The empty case is a diff that
    maps to no test (a script outside ``vultron/``, a module nothing
    imports): the local gate covers the change only, so it has nothing to
    run, and the unmapped paths are named on stderr (PAD-18-002).
    """
    if not selection.tests:
        return list(NO_TEST_GATE)
    return pytest_argv(selection)


def overlap(branch: Iterable[str], base: Iterable[str]) -> list[str]:
    """Paths changed on both sides since the merge base (PAD-18-004)."""
    return sorted(set(branch) & set(base))


def branch_overlap(git: GitRunner, start: str, base: str) -> list[str]:
    """Paths the branch and *base* both changed since *start*, their merge base.

    ``targeted-tests --overlap`` reports these paths and nothing else
    computes them. Two callers read that report, and neither runs a test on
    the overlap: ``sync-decision.sh``, whose ``no-merge`` verdict with
    ``merge_reason=deferred`` tells ``pr-execute`` the overlap is no reason
    to merge the base in (PAD-18-004), and the merger, which refreshes the
    Pull Request on GitHub instead (PAD-18-019).
    """
    return overlap(
        changed_paths(git, start), base_changed_paths(git, start, base)
    )
