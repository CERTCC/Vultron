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

"""The corpus reads no text at import, and its fact record is built once per run.

``_corpus`` is imported by every ratchet module and by the root
``conftest.py``, so text read at import was paid by every worker of every
run (TB-13-010).  The fact record (``_fact_record.py``) is built by one
process per run in the run's shared directory, written atomically, and read
by every worker (TB-13-011, TB-13-012, TB-13-013).

Spec: ``specs/testability.yaml`` TB-13-010 through TB-13-013.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from test.architecture import _corpus, _fact_record
from test.architecture._fact_record import ClassFacts, DecoratedFacts
from test.support import run_directory

pytest_plugins = ["pytester"]

#: Two corpus files, a root small enough to build a record from in a test.
_SMALL_ROOTS = (
    _corpus.REPO_ROOT / "test" / "architecture" / "_fact_record.py",
    _corpus.REPO_ROOT / "test" / "support" / "run_directory.py",
)

_SOURCE = '''
"""Module docstring."""
import os.path
from . import sibling
from .pkg import name as alias
import_module("vultron.enums")


@pytest.mark.spec("TB-13-011")
class Child(base.Parent, Mixin):
    """Class docstring."""

    label = "a label"

    @property
    def size(self):
        """Function docstring."""
        return compute(self.label, "an argument")


async def plain():
    await other.method()
'''


def test_facts_of_a_module_hold_what_the_ratchets_ask() -> None:
    """Each field holds its facts, and a docstring is not a string fact."""
    facts = _fact_record.facts_of_tree(
        _corpus.parse_inline(_SOURCE), "vultron.core"
    )
    # A call with a string first argument is an import by name, as
    # ``_corpus.import_sites`` reads it, so the marker ID counts too.
    assert facts.imports == (
        "TB-13-011",
        "os.path",
        "vultron.core",
        "vultron.core.pkg",
        "vultron.core.pkg.name",
        "vultron.core.sibling",
        "vultron.enums",
    )
    assert facts.calls == (
        "compute",
        "import_module",
        "method",
        "spec",
    )
    assert facts.classes == (
        ClassFacts("Child", 10, ("Mixin", "Parent", "base"), ("spec",)),
    )
    assert facts.decorated == (DecoratedFacts("size", 16, ("property",)),)
    assert facts.strings == (
        "TB-13-011",
        "a label",
        "an argument",
        "vultron.enums",
    )


def test_recorded_imports_are_the_names_imported_modules_finds() -> None:
    """The record and the tree helper read imports the same way, on real
    corpus files."""
    found = {}
    for path in _SMALL_ROOTS:
        tree = _corpus.tree_of(path)
        facts = _fact_record.facts_of_tree(tree, _corpus.package_of(path))
        assert set(facts.imports) == _corpus.imported_modules(
            tree, _corpus.package_of(path)
        )
        found[path] = facts.imports
    assert "test.architecture._corpus" in found[_SMALL_ROOTS[0]]


def test_the_record_reads_back_as_it_was_built(tmp_path: Path) -> None:
    """A record written and read again equals the record built in memory."""
    in_memory = _fact_record.load_record(None, _SMALL_ROOTS)
    assert set(in_memory) == set(_SMALL_ROOTS)
    assert _fact_record.load_record(tmp_path, _SMALL_ROOTS) == in_memory


@pytest.mark.spec("TB-13-013")
def test_a_record_is_built_once_and_is_its_directory_s_one_file(
    tmp_path: Path,
) -> None:
    """The first call builds, the next reads, and nothing else is left."""
    assert _fact_record.ensure_record(tmp_path, _SMALL_ROOTS) is True
    assert _fact_record.ensure_record(tmp_path, _SMALL_ROOTS) is False
    assert [path.name for path in tmp_path.iterdir()] == [
        _fact_record.RECORD_NAME
    ]


def test_the_queries_read_the_record_by_path(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``facts_of`` and ``facts_under`` answer from the record, in path
    order, and a path the record lacks is a ``KeyError``."""
    record = _fact_record.load_record(None, _SMALL_ROOTS)
    monkeypatch.setattr(_fact_record, "fact_record", lambda: record)
    first, second = _SMALL_ROOTS
    assert _fact_record.facts_of(first) == record[first]
    assert list(_fact_record.facts_under(_corpus.REPO_ROOT / "test")) == [
        (first, record[first]),
        (second, record[second]),
    ]
    assert list(_fact_record.facts_under(first.parent)) == [
        (first, record[first])
    ]
    with pytest.raises(KeyError):
        _fact_record.facts_of(_corpus.REPO_ROOT / "test" / "conftest.py")


def test_a_run_s_record_is_loaded_once_per_process(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The record for one run directory is read once and then shared, and
    it covers the corpus roots."""
    monkeypatch.setattr(_corpus, "SCAN_ROOTS", _SMALL_ROOTS)
    _fact_record._record_for.cache_clear()
    try:
        record = _fact_record._record_for(tmp_path)
        assert _fact_record._record_for(tmp_path) is record
        assert set(record) == set(_SMALL_ROOTS)
        assert (tmp_path / _fact_record.RECORD_NAME).is_file()
    finally:
        _fact_record._record_for.cache_clear()


@pytest.mark.spec("TB-13-012", "TB-13-013")
@pytest.mark.parametrize("failing", ["build", "replace"])
def test_a_failed_build_leaves_nothing_and_releases_the_lock(
    failing: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A build that raises, before or after its partial file is written,
    leaves no record and no partial file, and holds no lock: the next call
    builds."""

    def broken(*args: object, **kwargs: object) -> None:
        raise RuntimeError("build failed")

    with monkeypatch.context() as patched:
        if failing == "build":
            patched.setattr(_fact_record, "build", broken)
        else:
            patched.setattr(_fact_record.os, "replace", broken)
        with pytest.raises(RuntimeError, match="build failed"):
            _fact_record.ensure_record(tmp_path, _SMALL_ROOTS)
    assert list(tmp_path.iterdir()) == []
    assert _fact_record.ensure_record(tmp_path, _SMALL_ROOTS) is True


_KILLED_BUILDER = """
import os
import sys
from pathlib import Path

sys.path.insert(0, sys.argv[1])
from test.architecture import _fact_record  # noqa: E402

# Die after the partial file is written, before its rename, as a process
# the kernel kills mid-build does: no ``finally`` runs.
_fact_record.os.replace = lambda source, destination: os._exit(3)
_fact_record.ensure_record(
    Path(sys.argv[2]), tuple(Path(root) for root in sys.argv[3:])
)
"""


@pytest.mark.spec("TB-13-012", "TB-13-013")
def test_a_builder_killed_mid_build_leaves_only_the_next_record(
    tmp_path: Path,
) -> None:
    """A builder that dies holding the lock leaves a partial file and no
    record; the next ask gets the lock, builds, and removes the partial,
    so the directory still holds one file and no reader trusts the
    partial."""
    killed = subprocess.run(
        [
            sys.executable,
            "-I",
            "-c",
            _KILLED_BUILDER,
            str(_corpus.REPO_ROOT),
            str(tmp_path),
            *map(str, _SMALL_ROOTS),
        ],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert killed.returncode == 3, killed.stderr
    (left,) = [path.name for path in tmp_path.iterdir()]
    assert left.endswith(".partial"), left
    assert _fact_record.ensure_record(tmp_path, _SMALL_ROOTS) is True
    assert [path.name for path in tmp_path.iterdir()] == [
        _fact_record.RECORD_NAME
    ]
    assert set(_fact_record.load_record(tmp_path, _SMALL_ROOTS)) == set(
        _SMALL_ROOTS
    )


@pytest.mark.spec("TB-13-012")
def test_the_record_appears_only_by_its_rename(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """While the record is being written no file has its name, and the one
    rename moves the finished partial file onto it."""
    target = tmp_path / _fact_record.RECORD_NAME
    renames: list[tuple[str, str, bool]] = []
    real_replace = os.replace

    def spying(source: str | Path, destination: str | Path) -> None:
        renames.append((str(source), str(destination), Path(source).exists()))
        assert not target.exists(), "the record existed before its rename"
        real_replace(source, destination)

    monkeypatch.setattr(_fact_record.os, "replace", spying)
    assert _fact_record.ensure_record(tmp_path, _SMALL_ROOTS) is True
    ((source, destination, existed),) = renames
    assert destination == str(target)
    assert source != destination
    assert existed
    assert target.is_file()


def test_a_record_of_other_roots_is_refused(tmp_path: Path) -> None:
    """One directory holds one record; asking it for other roots raises
    rather than answering for files the caller did not ask about."""
    _fact_record.ensure_record(tmp_path, _SMALL_ROOTS)
    with pytest.raises(ValueError, match="roots"):
        _fact_record.load_record(tmp_path, _SMALL_ROOTS[:1])


def test_an_xdist_worker_shares_its_base_temp_directory_s_parent(
    tmp_path: Path,
) -> None:
    """A worker's base temp is ``<run>/popen-gwN``; a lone process's is the
    run's own, whose parent outlives the run."""
    base = tmp_path / "pytest-7"
    worker = base / "popen-gw3"
    assert run_directory.run_directory(worker, xdist_worker=True) == base
    assert run_directory.run_directory(base, xdist_worker=False) == base


class _ConfigWithoutFactory:
    """A config pytest gave no ``TempPathFactory``."""


def test_a_config_without_a_temp_path_factory_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A pytest that moved its factory fails the first ask loudly, rather
    than giving each process a directory of its own."""
    monkeypatch.setattr(run_directory, "_resolvers", [])
    run_directory.use(_ConfigWithoutFactory())  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="TempPathFactory"):
        run_directory.shared_run_directory()


def test_a_cleared_run_leaves_the_outer_run_s_directory(
    monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest
) -> None:
    """An inner session's end restores the outer one, a config that never
    named a run forgets nothing, and with no session there is no
    directory."""
    monkeypatch.setattr(run_directory, "_resolvers", [])
    assert run_directory.shared_run_directory() is None
    run_directory.use(request.config)
    outer = run_directory.shared_run_directory()
    assert outer is not None
    run_directory.clear(_ConfigWithoutFactory())  # type: ignore[arg-type]
    assert run_directory.shared_run_directory() == outer
    inner = _ConfigWithoutFactory()
    run_directory.use(inner)  # type: ignore[arg-type]
    run_directory.clear(inner)  # type: ignore[arg-type]
    assert run_directory.shared_run_directory() == outer
    run_directory.clear(request.config)
    assert run_directory.shared_run_directory() is None


def test_this_session_names_its_shared_run_directory(
    tmp_path_factory: pytest.TempPathFactory, request: pytest.FixtureRequest
) -> None:
    """The root ``conftest.py`` names the directory this very run shares."""
    basetemp = tmp_path_factory.getbasetemp()
    worker = hasattr(request.config, "workerinput")
    assert run_directory.shared_run_directory() == (
        basetemp.parent if worker else basetemp
    )


_PROBE = """
import json
import sys
from pathlib import Path

root = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(root))
opened = []


def hook(event, args):
    if event == "open" and isinstance(args[0], str):
        opened.append(args[0])


sys.addaudithook(hook)

from test.architecture import _corpus, _fact_record  # noqa: E402
from test.support import run_directory  # noqa: E402

loaded = {
    Path(module.__file__).resolve()
    for module in list(sys.modules.values())
    if getattr(module, "__file__", None)
}
suffixes = {".py", ".md", ".yaml", ".yml", ".txt"}


def texts():
    found = set()
    for name in opened:
        path = Path(name).resolve()
        if (
            path.is_relative_to(root)
            and path.suffix in suffixes
            and path not in loaded
            and "__pycache__" not in path.parts
        ):
            found.add(str(path))
    return sorted(found)


at_import = texts()
unimported = next(
    path
    for path in _corpus.paths_under(root / "vultron")
    if path.resolve() not in loaded
)
_corpus.source_of(unimported)
list(_corpus.all_docs())
list(_corpus.all_prose())
print(json.dumps({"at_import": at_import, "after_queries": texts()}))
"""


@pytest.mark.spec("TB-13-010")
def test_importing_the_corpus_reads_no_text() -> None:
    """A fresh interpreter importing the corpus and its record opens no
    source, docs or prose file beyond the modules it imports (TB-13-010).

    The counter-case is in the same process: its first queries open text,
    so an audit hook that saw nothing cannot pass the first assertion.
    """
    result = subprocess.run(
        [sys.executable, "-I", "-c", _PROBE, str(_corpus.REPO_ROOT)],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    reads = json.loads(result.stdout)
    assert reads["at_import"] == []
    after = reads["after_queries"]
    for root in ("vultron", "docs", "specs", "notes"):
        assert any(
            Path(path).is_relative_to(_corpus.REPO_ROOT.resolve() / root)
            for path in after
        ), f"no {root}/ read seen: the audit hook sees nothing"


#: Workers in the session below; each one asks for the record at once.
_WORKERS = 3

_SESSION_CEILING_SECONDS = 120

_CONFTEST = """
import time

from test.architecture import _fact_record
from test.support import run_directory

_real_build = _fact_record.build


def _slow_build(roots, **options):
    # Long enough that the workers' builds overlap without the lock.
    time.sleep(0.5)
    return _real_build(roots, **options)


_fact_record.build = _slow_build


def pytest_configure(config):
    run_directory.use(config)


def pytest_unconfigure(config):
    run_directory.clear(config)
"""

_ASKING_TEST = f"""
import json
import os
import time
from pathlib import Path

from test.architecture import _fact_record
from test.support import run_directory

ROOTS = tuple(Path(root) for root in json.loads(os.environ["RECORD_ROOTS"]))


def test_ask_for_the_record():
    barrier = Path(os.environ["RECORD_BARRIER"])
    (barrier / os.environ["PYTEST_XDIST_WORKER"]).touch()
    deadline = time.monotonic() + 60
    while len(list(barrier.iterdir())) < {_WORKERS}:
        assert time.monotonic() < deadline, "the workers never all started"
        time.sleep(0.01)
    directory = run_directory.shared_run_directory()
    built = _fact_record.ensure_record(directory, ROOTS)
    record = _fact_record.load_record(directory, ROOTS)
    with open(os.environ["RECORD_LOG"], "a", encoding="utf-8") as log:
        line = [str(directory), built, sorted(map(str, record))]
        log.write(json.dumps(line) + "\\n")
"""


@pytest.mark.spec("TB-13-011", "TB-13-012", "TB-13-013")
def test_one_process_builds_the_record_for_every_xdist_worker(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Workers asking at the same moment get one build, in the run's own
    directory, and every worker reads that one file (TB-13-011 through
    TB-13-013).

    ``--dist each`` runs the one test on every worker, a file barrier
    makes them ask together, and the child conftest slows the build, so a
    missing lock or a missing re-check under it builds more than once.
    """
    log = pytester.path / "record.log"
    barrier = pytester.path / "barrier"
    barrier.mkdir()
    monkeypatch.setenv("RECORD_LOG", str(log))
    monkeypatch.setenv("RECORD_BARRIER", str(barrier))
    monkeypatch.setenv(
        "RECORD_ROOTS", json.dumps([str(root) for root in _SMALL_ROOTS])
    )
    monkeypatch.setenv("PYTHONPATH", str(_corpus.REPO_ROOT))
    pytester.makeconftest(_CONFTEST)
    pytester.makepyfile(test_asking=_ASKING_TEST)

    result = pytester.runpytest_subprocess(
        "-n",
        str(_WORKERS),
        "--dist",
        "each",
        "-p",
        "no:cacheprovider",
        timeout=_SESSION_CEILING_SECONDS,
    )

    assert result.ret == pytest.ExitCode.OK, result.stdout.str()
    asks = [
        json.loads(line)
        for line in log.read_text(encoding="utf-8").splitlines()
    ]
    assert len(asks) == _WORKERS
    assert sum(built for _, built, _ in asks) == 1, asks
    directories = {Path(directory) for directory, _, _ in asks}
    assert len(directories) == 1, directories
    (directory,) = directories
    assert directory.parent == pytester.path
    assert directory.name.startswith("runpytest-")
    files = [path.name for path in directory.iterdir() if path.is_file()]
    assert files == [_fact_record.RECORD_NAME]
    expected = sorted(str(root) for root in _SMALL_ROOTS)
    assert all(paths == expected for _, _, paths in asks)
